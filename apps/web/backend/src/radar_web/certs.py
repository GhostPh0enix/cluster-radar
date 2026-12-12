"""Certifikáty ve webu (spec 50 + 51): sledované domény, běh cert-check jen pro ně a plánovaná kontrola.

Sledovaný host v clusteru se kontroluje přes cert-check `POST /api/v1/run {"hosts": [...]}` (všechny kontroly
CC1–CC6), host mimo cluster přes `POST /api/v1/check-host` (jen síťové kontroly). Výsledek je jeden běh ve tvaru
spec 01: `findings[]` + `targets[]`, u cíle navíc `certificate` (jen veřejná data).
"""

from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import Executor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import clients, demo
from .config import Settings
from .db import Database

MAX_WATCHED = 200
# RFC 1123: štítky 1–63 znaků, celé jméno max 253.
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
SUMMARY_KEYS = ("pass", "warn", "fail", "error", "skip")


def normalize_host(raw: str) -> tuple[str, int] | None:
    """`https://Shop.example.cz:8443/x` → (`shop.example.cz`, 8443). Neplatné jméno → None."""
    value = raw.strip().lower()
    value = re.sub(r"^[a-z][a-z0-9+.-]*://", "", value)
    value = value.split("/", 1)[0].split("?", 1)[0].rstrip(".")
    port = 443
    if ":" in value:
        value, _, port_s = value.partition(":")
        if not port_s.isdigit() or not 1 <= int(port_s) <= 65535:
            return None
        port = int(port_s)
    if not value or len(value) > 253 or "." not in value:
        return None
    if not all(LABEL.match(label) for label in value.split(".")):
        return None
    return value, port


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _certificate_of(body: dict[str, Any]) -> dict[str, Any] | None:
    """Certifikát z odpovědi check-host: `certificate` nahoře nebo v `result` (spec 21 to píše jako result.certificate)."""
    cert = body.get("certificate")
    if cert is None and isinstance(body.get("result"), dict):
        cert = body["result"].get("certificate")
    return cert if isinstance(cert, dict) else None


def merge_runs(watched: list[dict[str, Any]], cluster_run: dict[str, Any] | None,
               host_runs: dict[str, dict[str, Any]], errors: dict[str, str]) -> dict[str, Any]:
    """Spojí běh pro hosty v clusteru a kontroly jednotlivých hostů do jednoho běhu (spec 01)."""
    hosts = {w["host"] for w in watched}
    findings: list[dict[str, Any]] = []
    certificates: dict[str, dict[str, Any]] = {}
    if cluster_run:
        # Starší cert-check filtr `hosts` nezná a vrátí všechno: bereme jen sledované.
        findings += [f for f in cluster_run.get("findings", []) if (f.get("target") or {}).get("host") in hosts]
        for t in cluster_run.get("targets") or []:
            if t.get("certificate") and (t.get("target") or {}).get("host") in hosts:
                certificates[t["target"]["host"]] = t["certificate"]
    for host, body in host_runs.items():
        findings += body.get("findings", [])
        cert = _certificate_of(body)
        if cert:
            certificates[host] = cert
    for host, message in errors.items():
        findings.append({
            "module": "cert-check", "check": "check_host", "status": "error", "confidence": None,
            "target": {"kind": "Host", "namespace": None, "name": None, "host": host},
            "message": message, "evidence": [],
        })
    run = clients.add_targets({"findings": findings})
    for t in run["targets"]:
        t["certificate"] = certificates.get((t.get("target") or {}).get("host"))
    run["summary"] = {k: sum(1 for f in findings if f.get("status") == k) for k in SUMMARY_KEYS}
    run["hosts"] = sorted(hosts)
    return run


def check_watched(settings: Settings, watched: list[dict[str, Any]]) -> dict[str, Any]:
    """Skutečná kontrola přes cert-check (mimo demo)."""
    started = datetime.now(timezone.utc)
    hosts = [w["host"] for w in watched]
    cluster_run = clients.run_cert_check(settings, hosts)
    found = {(f.get("target") or {}).get("host") for f in cluster_run.get("findings", [])}
    host_runs: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    for w in watched:
        if w["host"] in found:
            continue
        try:
            host_runs[w["host"]] = clients.cert_check_host(settings, w["host"], w["port"])
        except clients.ModuleError as exc:
            errors[w["host"]] = str(exc)
    run = merge_runs(watched, cluster_run, host_runs, errors)
    run.update(module="cert-check", started_at=_iso(started), finished_at=_iso(datetime.now(timezone.utc)))
    return run


def discovered_targets(settings: Settings) -> list[dict[str, Any]]:
    return demo.cert_targets() if settings.demo else clients.cert_targets(settings)


class HostsIn(BaseModel):
    hosts: list[str] = Field(min_length=1, max_length=MAX_WATCHED)
    source: str = Field(default="manual", pattern="^(manual|discovered)$")


def register(app: FastAPI, db: Database, settings: Settings, pool: Executor, auth: list,
             current_settings: Callable[[], dict[str, Any]]) -> None:
    def job(run_id: str, watched: list[dict[str, Any]]) -> None:
        try:
            result = demo.cert_check_watched(watched) if settings.demo else check_watched(settings, watched)
            result["run_id"] = run_id
            db.finish_run(run_id, result)
        except clients.ModuleError as exc:
            db.finish_run(run_id, None, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - chyba se ukáže v UI, ne pád vlákna
            db.finish_run(run_id, None, error=f"Neočekávaná chyba: {type(exc).__name__}")

    def start(trigger: str) -> str | None:
        watched = db.list_watched()
        if not watched:
            return None
        run_id = str(uuid.uuid4())
        db.create_run(run_id, "cert-check", trigger=trigger)
        pool.submit(job, run_id, watched)
        return run_id

    @app.post("/api/runs/cert-check", dependencies=auth, status_code=202)
    def start_cert_check() -> dict[str, Any]:
        run_id = start("manual")
        if not run_id:
            raise HTTPException(409, "Nesledujete žádnou doménu. Nejdřív nějakou přidejte.")
        return {"run_id": run_id, "status": "running"}

    def watched_payload() -> list[dict[str, Any]]:
        return db.list_watched()

    @app.get("/api/cert/hosts", dependencies=auth)
    def list_hosts() -> dict[str, Any]:
        watched = watched_payload()
        names = {w["host"] for w in watched}
        error = None
        try:
            targets = discovered_targets(settings)
        except clients.ModuleError as exc:
            targets, error = [], str(exc)
        discovered: dict[str, dict[str, Any]] = {}
        for t in targets:
            host = (t.get("host") or "").lower()
            if not host or host in discovered:
                continue
            discovered[host] = {"host": host, "kind": t.get("kind"), "namespace": t.get("namespace"),
                                "name": t.get("name"), "watched": host in names}
        for w in watched:
            w["in_cluster"] = w["host"] in discovered
        return {"watched": watched, "discovered": sorted(discovered.values(), key=lambda d: d["host"]),
                "discovery_error": error}

    @app.post("/api/cert/hosts", dependencies=auth)
    def add_hosts(body: HostsIn) -> dict[str, Any]:
        parsed, invalid = [], []
        for raw in body.hosts:
            norm = normalize_host(raw)
            (parsed.append(norm) if norm else invalid.append(raw))
        if invalid:
            raise HTTPException(422, f"Neplatná doména: {', '.join(invalid[:5])}")
        if len({h for h, _ in parsed} | {w["host"] for w in db.list_watched()}) > MAX_WATCHED:
            raise HTTPException(422, f"Sledovat jde nejvýš {MAX_WATCHED} domén.")
        added = db.add_watched(parsed, body.source)
        return {"added": added, "watched": watched_payload()}

    @app.delete("/api/cert/hosts/{host}", dependencies=auth)
    def remove_host(host: str) -> dict[str, Any]:
        if not db.remove_watched(host.strip().lower()):
            raise HTTPException(404, "Doména se nesleduje.")
        return {"watched": watched_payload()}

    # ------------------------------------------------------------------ plánovaná kontrola (Nastavení)

    def due(now: datetime) -> bool:
        interval_h = int(current_settings().get("cert_check_interval_h") or 0)
        if interval_h <= 0:
            return False
        last = db.last_run_at("cert-check", "schedule")
        if not last:
            return True
        last_dt = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return now - last_dt >= timedelta(hours=interval_h)

    stop = threading.Event()

    def scheduler() -> None:
        # První kontrola až po minutě: start podu ani testy hned nic nespouští.
        while not stop.wait(60):
            try:
                if due(datetime.now(timezone.utc)):
                    start("schedule")  # prázdný seznam sledovaných = nic se nekontroluje
            except Exception:  # noqa: BLE001 - plánovač nesmí spadnout
                pass

    app.state.cert_scheduler_due = due
    app.state.cert_start = start
    threading.Thread(target=scheduler, name="radar-cert-schedule", daemon=True).start()
