"""Řízená porucha (spec 60) ve webu: proxy na chaos-check a trvalý záznam běhů (modul `chaos-check`).

Během běhu web vrací živý stav z chaos-check, po konci ho uloží do DB. V demo režimu (RADAR_DEMO=1)
simuluje zrychlený běh (sekundy místo minut).
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import Executor
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .config import Settings
from .db import Database

DEMO_SCENARIOS = [
    {"id": "K1", "title": "Pád aplikace", "description": "PodChaos pod-failure, podinfo 3 minuty neběží.",
     "kind": "PodChaos", "duration": "3m", "expected_alert": "ClusterRadarChaosTargetDown", "expected_result": "pass"},
    {"id": "K2", "title": "Výpadek sítě podu", "description": "NetworkChaos loss 100 %, pod je živý, ale nic z něj neodejde.",
     "kind": "NetworkChaos", "duration": "3m", "expected_alert": "ClusterRadarChaosTargetDown", "expected_result": "pass"},
    {"id": "K3", "title": "Pomalá odpověď", "description": "NetworkChaos delay 12 s, scrape timeout je 10 s.",
     "kind": "NetworkChaos", "duration": "3m", "expected_alert": "ClusterRadarChaosTargetDown", "expected_result": "pass"},
    {"id": "K4", "title": "Přetížené CPU bez alertu",
     "description": "StressChaos CPU 100 %. Na saturaci CPU žádné pravidlo není, alert nepřijde (slepé místo).",
     "kind": "StressChaos", "duration": "3m", "expected_alert": "ClusterRadarChaosCpuSaturated", "expected_result": "fail"},
]


class ChaosRunIn(BaseModel):
    scenario: str


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DemoChaos:
    """Zrychlená simulace chaos-check: 1 s simulace = 15 s skutečného běhu."""

    def __init__(self):
        self.runs: dict[str, dict[str, Any]] = {}

    def start(self, scenario: dict[str, Any]) -> str:
        run_id = str(uuid.uuid4())
        state = {"run_id": run_id, "module": "chaos-check", "scenario": scenario, "status": "running",
                 "phase": "preflight", "started_at": _iso(), "finished_at": None, "timeline": [], "findings": [],
                 "result": None, "matches_expectation": None, "error": None}
        self.runs[run_id] = state
        threading.Thread(target=self._simulate, args=(state,), daemon=True).start()
        return run_id

    @staticmethod
    def _simulate(st: dict[str, Any]) -> None:
        s = st["scenario"]
        has_rule = s["expected_result"] == "pass"
        alert = s["expected_alert"]

        def ev(offset, event, detail, phase=None):
            time.sleep(0.6)
            st["timeline"].append({"at": _iso(), "offset_s": offset, "event": event, "detail": detail})
            if phase:
                st["phase"] = phase

        def fnd(check, status, message):
            st["findings"].append({"module": "chaos-check", "check": check, "status": status, "confidence": "high",
                                   "target": {"kind": "Service", "namespace": "scn-chaos", "name": "podinfo"},
                                   "message": message, "evidence": []})

        fnd("alert_rule_present", "pass" if has_rule else "fail",
            f"Pravidlo {alert} {'existuje' if has_rule else 'v Prometheu neexistuje'}.")
        fnd("preflight_healthy", "pass", "Služba je v pořádku, alert nefiruje.")
        ev(0, "preflight", f"pravidlo={'ano' if has_rule else 'ne'}, target up=True")
        ev(1, "chaos_started", f"{s['kind']} cr-{s['id'].lower()}-demo, trvání {s['duration']}", "waiting_alert")
        if has_rule:
            ev(75, "alert_fired", f"{alert} za 74 s", "chaos_ending")
            fnd("alert_fired", "pass", f"Alert {alert} přišel 74 s po začátku poruchy.")
        else:
            ev(181, "alert_missing", f"{alert} nepřišel do 180 s", "chaos_ending")
            fnd("alert_fired", "fail", f"Alert {alert} nepřišel do 180 s. Slepé místo v alertingu.")
        ev(181, "chaos_ended", f"cr-{s['id'].lower()}-demo", "recovery")
        ev(222, "service_recovered", "za 41 s")
        fnd("service_recovered", "pass", "Služba se obnovila za 41 s.")
        if has_rule:
            ev(262, "alert_resolved", "za 40 s")
            fnd("alert_resolved", "pass", "Alert zmizel.")
        else:
            fnd("alert_resolved", "skip", "Alert nepřišel, není co ukončit.")
        st["summary"] = {k: sum(1 for f in st["findings"] if f["status"] == k) for k in ("pass", "warn", "fail", "error", "skip")}
        st["result"] = "fail" if any(f["status"] == "fail" for f in st["findings"]) else "pass"
        st["matches_expectation"] = st["result"] == s["expected_result"]
        st["finished_at"], st["phase"], st["status"] = _iso(), "finished", "done"


def register(app: FastAPI, db: Database, settings: Settings, pool: Executor, auth: list) -> None:
    demo = DemoChaos() if settings.demo else None
    base = settings.chaos_check_url.rstrip("/")

    # Běh, který zůstal "running" po restartu webu, už nikdo nesleduje (vlákno follow zaniklo) a blokoval by další.
    for r in db.list_runs("chaos-check", 50):
        if r["status"] == "running":
            db.finish_run(r["id"], None, error="Web se během běhu restartoval, výsledek je v chaos-check.")

    def remote(method: str, path: str, **kw) -> Any:
        try:
            resp = httpx.request(method, f"{base}{path}", timeout=15, **kw)
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"chaos-check není dostupný: {type(exc).__name__}") from None
        if resp.status_code >= 400:
            detail = (resp.json() or {}).get("error") if resp.headers.get("content-type", "").startswith("application/json") else None
            raise HTTPException(resp.status_code, detail or f"chaos-check vrátil HTTP {resp.status_code}")
        return resp.json()

    def live_state(chaos_id: str) -> dict[str, Any]:
        if demo:
            return demo.runs[chaos_id]
        return remote("GET", f"/api/v1/runs/{chaos_id}")

    def follow(web_id: str, chaos_id: str) -> None:
        """Čeká na konec běhu v chaos-check a uloží výsledek do DB (max ~20 min)."""
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            try:
                st = live_state(chaos_id)
            except HTTPException as exc:
                db.finish_run(web_id, None, error=str(exc.detail))
                return
            if st.get("status") != "running":
                db.finish_run(web_id, st, error=st.get("error"))
                return
            time.sleep(1 if demo else 5)
        db.finish_run(web_id, None, error="Běh neskončil do 20 minut.")

    @app.get("/api/chaos/scenarios", dependencies=auth)
    def scenarios() -> list[dict[str, Any]]:
        return DEMO_SCENARIOS if demo else remote("GET", "/api/v1/scenarios")

    @app.post("/api/chaos/runs", dependencies=auth, status_code=202)
    def start(body: ChaosRunIn) -> dict[str, Any]:
        if any(r["status"] == "running" for r in db.list_runs("chaos-check", 5)):
            raise HTTPException(409, "Už běží jiná porucha. Počkejte na její konec.")
        if demo:
            scenario = next((s for s in DEMO_SCENARIOS if s["id"] == body.scenario), None)
            if not scenario:
                raise HTTPException(404, "Scénář neexistuje.")
            chaos_id = demo.start(scenario)
        else:
            chaos_id = remote("POST", "/api/v1/run", json={"scenario": body.scenario})["run_id"]
        web_id = str(uuid.uuid4())
        db.create_run(web_id, "chaos-check", external_id=chaos_id)
        pool.submit(follow, web_id, chaos_id)
        return {"id": web_id, "status": "running"}

    @app.get("/api/chaos/runs", dependencies=auth)
    def runs() -> list[dict[str, Any]]:
        out = []
        for r in db.list_runs("chaos-check", 30):
            full = db.get_run(r["id"]) or r
            res = full.get("result") or {}
            out.append({**r, "scenario": (res.get("scenario") or {}).get("id"), "result_status": res.get("result"),
                        "matches_expectation": res.get("matches_expectation")})
        return out

    @app.get("/api/chaos/runs/{run_id}", dependencies=auth)
    def get(run_id: str) -> dict[str, Any]:
        r = db.get_run(run_id)
        if not r:
            raise HTTPException(404, "Běh neexistuje.")
        if r["status"] == "running" and r.get("external_id"):
            try:
                return {**r, "live": live_state(r["external_id"])}
            except (HTTPException, KeyError):
                return r
        return r
