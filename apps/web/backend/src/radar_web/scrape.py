"""Kontrola sběru metrik pro seznam služeb (proposal cíl 2, spec 30 + 50, sledované služby spec 52).

Vstup jsou sledované služby (tabulka `watched_services`, za profil dat) nebo jednorázový seznam (text nebo CSV).
Pro každou službu web zavolá scrape-check `POST /api/v1/check` a výsledky uloží jako jeden běh modulu `scrape-check`. V demo režimu vrací výsledky pro demo
prostředí (spec 32) a měřicí sadu („první fail“ ze spec 30, scénáře S00–S10).
"""

from __future__ import annotations

import re
import uuid
from concurrent.futures import Executor
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import clients
from .config import Settings
from .db import Database

CHECKS = [
    ("service_exists", "SC1"),
    ("endpoints_ready", "SC2"),
    ("scrape_config_present", "SC3"),
    ("scrape_port_match", "SC4"),
    ("selected_by_prometheus", "SC5"),
    ("target_active", "SC6"),
    ("target_healthy", "SC7"),
    ("series_present", "SC8"),
]
SEVERITY = {"error": 4, "fail": 3, "warn": 2, "pass": 1, "skip": 0}
MAX_SERVICES = 50
NAME = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")


def parse_services(text: str) -> list[dict[str, str]]:
    """Řádky `namespace/service`, `namespace,service` nebo `namespace service`. Hlavička CSV a # se přeskočí."""
    out: list[dict[str, str]] = []
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in re.split(r"[/,;\s]+", line) if p.strip()]
        if len(parts) < 2 or parts[0].lower() == "namespace":
            continue
        ns, svc = parts[0].lower(), parts[1].lower()
        if not (NAME.match(ns) and NAME.match(svc)) or (ns, svc) in seen:
            continue
        seen.add((ns, svc))
        out.append({"namespace": ns, "service": svc})
    return out


def check_service(settings: Settings, namespace: str, service: str) -> dict[str, Any]:
    url = f"{settings.scrape_check_url.rstrip('/')}/api/v1/check"
    try:
        resp = httpx.post(url, json={"namespace": namespace, "service": service}, timeout=settings.scrape_check_timeout_s)
    except httpx.HTTPError as exc:
        raise clients.ModuleError(f"scrape-check není dostupný: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise clients.ModuleError(f"scrape-check vrátil HTTP {resp.status_code}")
    return resp.json()


def service_result(namespace: str, service: str, run: dict[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Souhrn jedné služby: nejhorší status, první problém, stav každé kontroly."""
    if error:
        return {"namespace": namespace, "service": service, "status": "error", "checks": {},
                "first_problem": None, "message": error, "findings": []}
    findings = (run or {}).get("findings", [])
    checks = {f.get("check"): f.get("status") for f in findings}
    status = max((f.get("status", "skip") for f in findings), key=lambda s: SEVERITY.get(s, 0), default="error")
    first = next((f for f in findings if f.get("status") in ("fail", "error", "warn")), None)
    return {
        "namespace": namespace,
        "service": service,
        "status": status,
        "checks": checks,
        "first_problem": first.get("check") if first else None,
        "message": first.get("message") if first else "Metriky se sbírají.",
        "findings": findings,
    }


# --------------------------------------------------------------------------- demo (RADAR_DEMO=1)

# Spec 30, tabulka Testy: první fail a zpráva podle scénáře.
DEMO_FIRST_FAIL = {
    "scn-01": ("scrape_config_present", "Žádný ServiceMonitor ani PodMonitor nevybírá Service podinfo."),
    "scn-02": ("scrape_config_present", "Monitor podinfo existuje, ale jeho selector app: pod-info neodpovídá labelům Service."),
    "scn-03": ("scrape_port_match", "Monitor scrapuje port metrics, Service má jen port http."),
    "scn-04": ("selected_by_prometheus", "Monitor nemá label release: kps, Prometheus ho nevybere."),
    "scn-05": ("target_healthy", "Target je down: server returned HTTP status 404 Not Found."),
    "scn-06": ("target_healthy", "Target je down: dial tcp :9797: connection refused."),
    "scn-07": ("target_healthy", "Target je down: context deadline exceeded."),
    "scn-08": ("target_healthy", "Target je down: context deadline exceeded."),
    "scn-09": ("target_healthy", "Target je down: context deadline exceeded."),
    "scn-10": ("endpoints_ready", "Service nemá žádnou ready adresu (selector app: podinfo-v2, pody mají app: podinfo)."),
}


# Demo prostředí (spec 32, e-shop Pražírna): stejné poruchy v realistických službách. None = bez problému.
DEMO_SERVICES_FIRST_FAIL: dict[str, tuple[str, str] | None] = {
    "shop/storefront": None,
    "shop/catalog": ("scrape_config_present", "Žádný ServiceMonitor ani PodMonitor nevybírá Service catalog."),
    "shop/reviews": ("scrape_config_present", "Monitor reviews existuje, ale jeho selector app: review neodpovídá labelům Service."),
    "shop/cart": ("scrape_port_match", "Monitor scrapuje port metrics, Service cart má jen port http."),
    "notifications/mailer": ("selected_by_prometheus", "Monitor mailer nemá label release: kps, Prometheus ho nevybere."),
    "search/search-api": ("target_healthy", "Target je down: server returned HTTP status 404 Not Found."),
    "search/indexer": ("target_healthy", "Target je down: dial tcp :9797: connection refused."),
    "checkout/checkout": ("target_healthy", "Target je down: context deadline exceeded."),
    "payments/payments": ("target_healthy", "Target je down: context deadline exceeded."),
    "shop/recommendations": ("target_healthy", "Target je down: context deadline exceeded."),
    "shop/inventory": ("endpoints_ready", "Service nemá žádnou ready adresu (selector app: inventory-v2, pody mají app: inventory)."),
    "orders/orders-api": None,
    "orders/order-worker": None,
}


def demo_check(namespace: str, service: str) -> dict[str, Any]:
    key = f"{namespace}/{service}"
    if key in DEMO_SERVICES_FIRST_FAIL:
        first = DEMO_SERVICES_FIRST_FAIL[key]
    elif service == "podinfo" and (namespace in DEMO_FIRST_FAIL or namespace in ("scn-00", "scn-cert")):
        first = DEMO_FIRST_FAIL.get(namespace)
    else:
        first = ("service_exists", f"Service {namespace}/{service} neexistuje.")
    findings, failed = [], False
    for check, _ in CHECKS:
        if failed:
            status, message = "skip", "Nespuštěno, předchozí kontrola selhala."
        elif first and check == first[0]:
            status, message, failed = "fail", first[1], True
        else:
            status, message = "pass", "Kontrola prošla."
        findings.append({
            "module": "scrape-check", "check": check, "status": status, "confidence": "high",
            "target": {"kind": "Service", "namespace": namespace, "name": service},
            "message": message,
            "evidence": [{"source": "prometheus" if check.startswith(("target", "series")) else "k8s",
                          "query": f"{check} {namespace}/{service}", "result": "ukázková data (RADAR_DEMO=1)"}],
        })
    return {"module": "scrape-check", "findings": findings}


# --------------------------------------------------------------------------- API


class ScrapeRunIn(BaseModel):
    # Bez seznamu (nebo prázdný) = sledované služby.
    services: str | None = Field(default=None, max_length=20000)


class ServicesIn(BaseModel):
    services: list[str] = Field(min_length=1, max_length=MAX_SERVICES)
    source: str = Field(default="manual", pattern="^(manual|chat)$")


def normalize_service(raw: str) -> tuple[str, str] | None:
    """`Shop/Storefront` → (`shop`, `storefront`). Neplatné jméno → None."""
    parsed = parse_services(raw)
    return (parsed[0]["namespace"], parsed[0]["service"]) if len(parsed) == 1 else None


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def register(app: FastAPI, db: Database, settings: Settings, pool: Executor, auth: list) -> None:
    def job(run_id: str, services: list[dict[str, str]]) -> None:
        started = now_iso()
        results = []
        try:
            for s in services:
                try:
                    run = demo_check(**s) if settings.demo else check_service(settings, s["namespace"], s["service"])
                    results.append(service_result(s["namespace"], s["service"], run))
                except clients.ModuleError as exc:
                    results.append(service_result(s["namespace"], s["service"], None, error=str(exc)))
            summary = {k: sum(1 for r in results if r["status"] == k) for k in ("pass", "warn", "fail", "error", "skip")}
            db.finish_run(run_id, {
                "run_id": run_id, "module": "scrape-check", "started_at": started, "finished_at": now_iso(),
                "summary": summary, "services": results,
            })
        except Exception as exc:  # noqa: BLE001 - chyba se ukáže v UI
            db.finish_run(run_id, None, error=f"Neočekávaná chyba: {type(exc).__name__}")

    def start_run(services: list[dict[str, str]], trigger: str = "manual") -> str:
        run_id = str(uuid.uuid4())
        db.create_run(run_id, "scrape-check", trigger=trigger)
        pool.submit(job, run_id, services)
        return run_id

    def watched() -> list[dict[str, str]]:
        return [{"namespace": w["namespace"], "service": w["service"]} for w in db.list_watched_services()]

    def start_watched(trigger: str) -> str | None:
        services = watched()
        return start_run(services, trigger) if services else None

    @app.post("/api/runs/scrape-check", dependencies=auth, status_code=202)
    def start(body: ScrapeRunIn | None = None) -> dict[str, Any]:
        text = (body.services if body else None) or ""
        if text.strip():
            services = parse_services(text)
            if not services:
                raise HTTPException(422, "Žádná platná služba. Formát: namespace/service na řádek.")
        else:
            services = watched()
            if not services:
                raise HTTPException(409, "Nesledujete žádnou službu. Nejdřív nějakou přidejte.")
        if len(services) > MAX_SERVICES:
            raise HTTPException(422, f"Najednou nejvýš {MAX_SERVICES} služeb.")
        run_id = start_run(services)
        return {"run_id": run_id, "status": "running", "services": len(services)}

    # ------------------------------------------------------------------ sledované služby (spec 52)

    @app.get("/api/metrics/services", dependencies=auth)
    def list_services() -> dict[str, Any]:
        return {"services": db.list_watched_services()}

    @app.post("/api/metrics/services", dependencies=auth)
    def add_services(body: ServicesIn) -> dict[str, Any]:
        parsed, invalid = [], []
        for raw in body.services:
            norm = normalize_service(raw)
            (parsed.append(norm) if norm else invalid.append(raw))
        if invalid:
            raise HTTPException(422, f"Neplatná služba (namespace/service): {', '.join(invalid[:5])}")
        current = {(w["namespace"], w["service"]) for w in db.list_watched_services()}
        if len(current | set(parsed)) > MAX_SERVICES:
            raise HTTPException(422, f"Sledovat jde nejvýš {MAX_SERVICES} služeb.")
        added = db.add_watched_services(parsed, body.source)
        return {"added": added, "services": db.list_watched_services()}

    @app.delete("/api/metrics/services/{namespace}/{service}", dependencies=auth)
    def remove_service(namespace: str, service: str) -> dict[str, Any]:
        if not db.remove_watched_service(namespace.strip().lower(), service.strip().lower()):
            raise HTTPException(404, "Služba se nesleduje.")
        return {"services": db.list_watched_services()}

    app.state.scrape_start = start_watched
