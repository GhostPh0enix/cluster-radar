"""Řízená porucha (spec 60, 61) ve webu: proxy na chaos-check, uložené testy a trvalý záznam běhů.

Builtin scénáře (K*, D*) dává chaos-check, uložené testy (U-<8 znaků>) jsou v tabulce `chaos_scenarios` a chaos-check
je dostane inline. Během běhu web vrací živý stav z chaos-check, po konci ho uloží do DB. V demo režimu
(RADAR_DEMO=1) web validuje sám (věrohodný plán) a simuluje zrychlený běh (sekundy místo minut).
"""

from __future__ import annotations

import re
import secrets
import threading
import time
import uuid
from concurrent.futures import Executor
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import Settings
from .db import Database
from .demo import CHAOS_PROPOSALS

KINDS = ("PodChaos", "StressChaos", "NetworkPolicy", "NodeFailure")
SAVED_ID = re.compile(r"^U-[a-z0-9]{8}$")

_K_TARGET = {"namespace": "scn-chaos", "services": ["podinfo"], "node": None}
DEMO_SCENARIOS: list[dict[str, Any]] = [
    {"id": "K1", "title": "Pád aplikace", "description": "PodChaos pod-failure, podinfo 3 minuty neběží.",
     "kind": "PodChaos", "duration": "3m", "target": _K_TARGET, "spec": {"action": "pod-failure", "mode": "all"},
     "expected_alert": "ClusterRadarChaosTargetDown", "expected_result": "pass", "source": "builtin"},
    {"id": "K2", "title": "Síťová politika odřízne Prometheus",
     "description": "NetworkPolicy pustí na podinfo všechny namespace kromě monitoring. Vynucuje Cilium.",
     "kind": "NetworkPolicy", "duration": "3m", "target": _K_TARGET, "spec": {"policyTypes": ["Ingress"]},
     "expected_alert": "ClusterRadarChaosTargetDown", "expected_result": "pass", "source": "builtin"},
    {"id": "K4", "title": "Přetížené CPU bez alertu",
     "description": "StressChaos CPU 100 %. Na saturaci CPU žádné pravidlo není, alert nepřijde (slepé místo).",
     "kind": "StressChaos", "duration": "3m", "target": _K_TARGET,
     "spec": {"mode": "all", "stressors": {"cpu": {"workers": 2, "load": 100}}},
     "expected_alert": "ClusterRadarChaosCpuSaturated", "expected_result": "fail", "source": "builtin"},
    # D1–D3 z ConfigMap shop/prazirna-chaos-scenarios (spec 61, demo prostředí)
    *({**CHAOS_PROPOSALS[key], "id": sid, "source": "builtin"}
      for sid, key in (("D1", "storefront"), ("D2", "node"), ("D3", "cpu"))),
]

# Demo cluster (spec 32 + 61): povolené namespace, služby (počet podů), workery, pravidla alertů.
DEMO_ALLOWED = ("shop", "orders", "scn-chaos")  # label cluster-radar/chaos=allowed + CHAOS_NAMESPACE
DEMO_PROTECTED = ("kube-system", "monitoring", "cluster-radar", "kagent", "argocd", "chaos-mesh")
DEMO_SERVICES = {
    "shop": {"storefront": 2, "catalog": 1, "reviews": 1, "cart": 1, "recommendations": 1, "inventory": 1},
    "orders": {"orders-api": 2, "order-worker": 1},
    "scn-chaos": {"podinfo": 1},
}
DEMO_NODES = [
    {"name": "kube-worker-1", "ready": True, "schedulable": True, "pods_in_allowed": 4},
    {"name": "kube-worker-2", "ready": True, "schedulable": True, "pods_in_allowed": 7},
    {"name": "kube-worker-3", "ready": True, "schedulable": True, "pods_in_allowed": 3},
]
DEMO_CONTROL_PLANE = ("kube-cp-1",)
DEMO_AUTO_NODE = "kube-worker-2"  # nejvíc podů orders-api a order-worker
DEMO_RULES = ("PrazirnaServiceDown", "ClusterRadarChaosTargetDown")


class ScenarioIn(BaseModel):
    scenario: dict[str, Any]


class ChaosRunIn(BaseModel):
    # ID builtin (K1, D2) nebo uloženého testu (U-…), případně celý scénář inline (návrh agenta).
    scenario: str | dict[str, Any]


class Invalid(Exception):
    """Scénář neprošel validací (chaos-check 422 nebo demo validace)."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def duration_s(value: Any) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*(s|m)\s*", str(value or ""))
    if not m:
        return None
    return int(m.group(1)) * (60 if m.group(2) == "m" else 1)


def demo_validate(raw: dict[str, Any]) -> dict[str, Any]:
    """Demo náhrada chaos-check `POST /api/v1/validate`: pravidla ze spec 61 nad demo clusterem."""
    errors: list[str] = []
    kind = raw.get("kind")
    target = raw.get("target") or {}
    ns = target.get("namespace")
    services = target.get("services") or []
    node = target.get("node")
    if not str(raw.get("title") or "").strip():
        errors.append("Chybí title.")
    if kind not in KINDS:
        errors.append(f"Neznámý kind {kind!r} (povolené: {', '.join(KINDS)}).")
    dur = duration_s(raw.get("duration"))
    if dur is None:
        errors.append("duration musí být např. 30s nebo 3m.")
    elif not 30 <= dur <= 300:
        errors.append("duration musí být 30s–5m.")
    if ns in DEMO_PROTECTED:
        errors.append(f"Namespace {ns} je chráněný, porucha v něm nejde.")
    elif ns not in DEMO_ALLOWED:
        errors.append(f"Namespace {ns!r} nemá label cluster-radar/chaos=allowed.")
    if not isinstance(services, list) or not 1 <= len(services) <= 5:
        errors.append("target.services musí mít 1–5 služeb.")
        services = []
    elif ns in DEMO_SERVICES:
        errors += [f"Service {ns}/{s} neexistuje." for s in services if s not in DEMO_SERVICES[ns]]
    resolved = None
    if kind == "NodeFailure":
        workers = [n["name"] for n in DEMO_NODES]
        if node in (None, ""):
            errors.append("NodeFailure potřebuje target.node (jméno workeru nebo auto).")
        elif node == "auto":
            resolved = DEMO_AUTO_NODE
        elif node in DEMO_CONTROL_PLANE:
            errors.append(f"Node {node} je control-plane, výpadek jde jen na worker.")
        elif node not in workers:
            errors.append(f"Worker {node} neexistuje (workery: {', '.join(workers)}).")
        else:
            resolved = node
    elif node not in (None, ""):
        errors.append("target.node jde jen u NodeFailure.")
    alert = raw.get("expected_alert")
    if not alert:
        errors.append("Chybí expected_alert.")
    if raw.get("expected_result", "pass") not in ("pass", "fail"):
        errors.append("expected_result musí být pass nebo fail.")
    if errors:
        raise Invalid(errors)

    pods = DEMO_SERVICES.get(ns, {})
    pod_count = next(n["pods_in_allowed"] for n in DEMO_NODES if n["name"] == resolved) if resolved \
        else sum(pods.get(s, 0) for s in services)
    rule = alert in DEMO_RULES
    expected = raw.get("expected_result", "pass")
    scenario = {
        **({"id": raw["id"]} if raw.get("id") else {}),
        "title": raw["title"].strip(),
        "description": raw.get("description") or "",
        "kind": kind,
        "duration": str(raw["duration"]).strip(),
        "target": {"namespace": ns, "services": services, "node": node if kind == "NodeFailure" else None},
        **({} if kind == "NodeFailure" else {"spec": raw.get("spec") or {}}),
        "expected_alert": alert,
        "expected_alert_labels": raw.get("expected_alert_labels") or {},
        "alert_timeout_s": int(raw.get("alert_timeout_s") or 180),
        "recovery_timeout_s": int(raw.get("recovery_timeout_s") or 300),
        "expected_result": expected,
        "source": raw.get("source") or "user",
    }
    warnings = []
    if not rule:
        warnings.append(f"Pravidlo {alert} v Prometheu neexistuje, alert nepřijde (slepé místo).")
        if expected == "pass":
            warnings.append("Čekáte, že alert přijde, ale pravidlo chybí: test nejspíš skončí proti očekávání.")
    elif expected == "fail":
        warnings.append(f"Pravidlo {alert} existuje, alert nejspíš přijde (čekáte slepé místo).")
    if resolved:
        warnings.append(f"Node {resolved} bude po dobu testu cordon a výpadek postihne všech {pod_count} podů "
                        "z povolených namespace na něm.")
    plan = {"namespace": ns, "services": services, "pods": pod_count, "node": resolved, "rule_exists": rule,
            "duration_s": dur}
    return {"scenario": scenario, "warnings": warnings, "plan": plan}


class DemoChaos:
    """Zrychlená simulace chaos-check: ~0,6 s na událost místo minut."""

    def __init__(self):
        self.runs: dict[str, dict[str, Any]] = {}

    def start(self, scenario: dict[str, Any], plan: dict[str, Any] | None = None) -> str:
        run_id = str(uuid.uuid4())
        state = {"run_id": run_id, "module": "chaos-check", "scenario": scenario, "plan": plan,
                 "node": (plan or {}).get("node"), "status": "running", "phase": "preflight", "started_at": _iso(),
                 "finished_at": None, "timeline": [], "findings": [], "result": None, "matches_expectation": None,
                 "error": None}
        self.runs[run_id] = state
        threading.Thread(target=self._simulate, args=(state,), daemon=True).start()
        return run_id

    @staticmethod
    def _simulate(st: dict[str, Any]) -> None:
        s = st["scenario"]
        alert = s["expected_alert"]
        has_rule = alert in DEMO_RULES
        target = s.get("target") or _K_TARGET
        ns, services, node = target["namespace"], target["services"], st.get("node")
        cr = f"cr-{(s.get('id') or 'navrh').lower()}-demo"
        dur = duration_s(s.get("duration")) or 180
        limit = int(s.get("alert_timeout_s") or 180)

        def ev(offset, event, detail, phase=None):
            time.sleep(0.6)
            st["timeline"].append({"at": _iso(), "offset_s": offset, "event": event, "detail": detail})
            if phase:
                st["phase"] = phase

        def fnd(check, status, message):
            st["findings"].append({"module": "chaos-check", "check": check, "status": status, "confidence": "high",
                                   "target": {"kind": "Service", "namespace": ns, "name": ", ".join(services)},
                                   "message": message, "evidence": []})

        fnd("alert_rule_present", "pass" if has_rule else "fail",
            f"Pravidlo {alert} {'existuje' if has_rule else 'v Prometheu neexistuje'}.")
        fnd("preflight_healthy", "pass", "Služby jsou v pořádku, alert nefiruje.")
        ev(0, "preflight", f"pravidlo={'ano' if has_rule else 'ne'}, up: " + ", ".join(f"{ns}/{x}" for x in services))
        if node:
            ev(1, "node_cordoned", f"{node} (cluster-radar/cordoned-by={st['run_id'][:8]})")
            ev(1, "chaos_started", f"PodChaos {cr} pod-failure, nodes: [{node}], trvání {s['duration']}", "waiting_alert")
        else:
            ev(1, "chaos_started", f"{s['kind']} {cr}, trvání {s['duration']}", "waiting_alert")
        if has_rule:
            ev(75, "alert_fired", f"{alert} za 74 s", "chaos_ending")
            fnd("alert_fired", "pass", f"Alert {alert} přišel 74 s po začátku poruchy.")
        else:
            ev(limit + 1, "alert_missing", f"{alert} nepřišel do {limit} s", "chaos_ending")
            fnd("alert_fired", "fail", f"Alert {alert} nepřišel do {limit} s. Slepé místo v alertingu.")
        end = (dur if has_rule else max(dur, limit)) + 1  # časová osa jde popořadě
        ev(end, "chaos_ended", cr, "recovery")
        if node:
            ev(end, "node_uncordoned", node)
        ev(end + 41, "service_recovered", "za 41 s")
        fnd("service_recovered", "pass", "Služby se obnovily za 41 s.")
        if has_rule:
            ev(end + 81, "alert_resolved", "za 80 s")
            fnd("alert_resolved", "pass", "Alert zmizel.")
        else:
            fnd("alert_resolved", "skip", "Alert nepřišel, není co ukončit.")
        st["summary"] = {k: sum(1 for f in st["findings"] if f["status"] == k) for k in ("pass", "warn", "fail", "error", "skip")}
        st["result"] = "fail" if any(f["status"] == "fail" for f in st["findings"]) else "pass"
        st["matches_expectation"] = st["result"] == s.get("expected_result", "pass")
        st["finished_at"], st["phase"], st["status"] = _iso(), "finished", "done"


def last_run_view(r: dict[str, Any] | None) -> dict[str, Any] | None:
    """Poslední běh testu pro seznam: stav, výsledek, za kolik přišel alert."""
    if not r:
        return None
    res = r.get("result") or {}
    tl = res.get("timeline") or []
    t0 = next((e["offset_s"] for e in tl if e.get("event") == "chaos_started"), None)
    t1 = next((e["offset_s"] for e in tl if e.get("event") == "alert_fired"), None)
    return {"id": r["id"], "status": r["status"], "started_at": r["started_at"], "finished_at": r.get("finished_at"),
            "result": res.get("result"), "matches_expectation": res.get("matches_expectation"),
            "alert_after_s": round(t1 - t0) if t0 is not None and t1 is not None else None, "error": r.get("error")}


def _error_detail(resp: httpx.Response) -> tuple[str | None, list[str]]:
    try:
        body = resp.json()
    except ValueError:
        return None, []
    if not isinstance(body, dict):
        return None, []
    errors = [str(e) for e in body.get("errors") or []]
    return body.get("error") or body.get("detail") or ("; ".join(errors) or None), errors


def register(app: FastAPI, db: Database, settings: Settings, pool: Executor, auth: list) -> None:
    demo = DemoChaos() if settings.demo else None
    base = settings.chaos_check_url.rstrip("/")

    # Běh, který zůstal "running" po restartu webu, už nikdo nesleduje (vlákno follow zaniklo) a blokoval by další.
    for r in db.list_runs("chaos-check", 50):
        if r["status"] == "running":
            db.finish_run(r["id"], None, error="Web se během běhu restartoval, výsledek je v chaos-check.")

    def request(method: str, path: str, **kw) -> httpx.Response:
        try:
            return httpx.request(method, f"{base}{path}", timeout=15, **kw)
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"chaos-check není dostupný: {type(exc).__name__}") from None

    def remote(method: str, path: str, **kw) -> Any:
        resp = request(method, path, **kw)
        if resp.status_code >= 400:
            detail, _ = _error_detail(resp)
            raise HTTPException(resp.status_code, detail or f"chaos-check vrátil HTTP {resp.status_code}")
        return resp.json()

    def validate(scenario: dict[str, Any]) -> dict[str, Any]:
        """{"scenario": normalizovaný, "warnings", "plan"}; neplatný scénář = Invalid."""
        if demo:
            return demo_validate(scenario)
        resp = request("POST", "/api/v1/validate", json={"scenario": scenario})
        if resp.status_code == 422:
            detail, errors = _error_detail(resp)
            raise Invalid(errors or [detail or "Scénář neprošel validací."])
        if resp.status_code >= 400:
            detail, _ = _error_detail(resp)
            raise HTTPException(resp.status_code, detail or f"chaos-check vrátil HTTP {resp.status_code}")
        return resp.json()

    def invalid_response(exc: Invalid) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "errors": exc.errors}, status_code=422)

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

    def saved_scenario(row: dict[str, Any]) -> dict[str, Any]:
        return {**row["scenario_json"], "id": row["id"], "source": row["source"], "created_at": row["created_at"]}

    @app.get("/api/chaos/scenarios", dependencies=auth)
    def scenarios() -> list[dict[str, Any]]:
        """Builtin z chaos-check + uložené testy, u každého poslední běh."""
        builtin = DEMO_SCENARIOS if demo else remote("GET", "/api/v1/scenarios")
        last = db.last_runs_by_scenario()
        out = []
        for s in [*builtin, *(saved_scenario(r) for r in db.list_chaos_scenarios())]:
            saved = bool(SAVED_ID.match(str(s.get("id"))))
            out.append({**s, "source": s.get("source") or ("user" if saved else "builtin"), "saved": saved,
                        "last_run": last_run_view(last.get(s.get("id")))})
        return out

    @app.post("/api/chaos/scenarios", dependencies=auth, status_code=201)
    def save_scenario(body: ScenarioIn) -> Any:
        """Uloží test (po validaci) pod novým ID U-<8 znaků>."""
        raw = {k: v for k, v in body.scenario.items() if k not in ("id", "created_at", "saved", "last_run")}
        source = raw.get("source") if raw.get("source") in ("user", "agent") else "user"
        try:
            normalized = validate({**raw, "source": source})["scenario"]
        except Invalid as exc:
            return invalid_response(exc)
        scenario_id = f"U-{secrets.token_hex(4)}"
        normalized = {**normalized, "id": scenario_id, "source": source}
        return saved_scenario(db.add_chaos_scenario(scenario_id, normalized, source))

    @app.delete("/api/chaos/scenarios/{scenario_id}", dependencies=auth)
    def delete_scenario(scenario_id: str) -> dict[str, Any]:
        if not SAVED_ID.match(scenario_id):
            raise HTTPException(400, "Smazat jde jen uložený test (U-…).")
        if not db.remove_chaos_scenario(scenario_id):
            raise HTTPException(404, "Test neexistuje.")
        return {"deleted": scenario_id}

    @app.post("/api/chaos/validate", dependencies=auth)
    def validate_scenario(body: ScenarioIn) -> Any:
        """Proxy na chaos-check `POST /api/v1/validate`: 200 {scenario, warnings, plan} nebo 422 {errors}."""
        try:
            return validate(body.scenario)
        except Invalid as exc:
            return invalid_response(exc)

    @app.get("/api/chaos/nodes", dependencies=auth)
    def nodes() -> list[dict[str, Any]]:
        return DEMO_NODES if demo else remote("GET", "/api/v1/nodes")

    @app.post("/api/chaos/runs", dependencies=auth, status_code=202)
    def start(body: ChaosRunIn) -> Any:
        if any(r["status"] == "running" for r in db.list_runs("chaos-check", 5)):
            raise HTTPException(409, "Už běží jiná porucha. Počkejte na její konec.")
        ref = body.scenario
        if isinstance(ref, str) and SAVED_ID.match(ref):
            row = db.get_chaos_scenario(ref)
            if not row:
                raise HTTPException(404, "Test neexistuje.")
            scenario: dict[str, Any] | None = {**row["scenario_json"], "id": ref, "source": row["source"]}
        elif isinstance(ref, str):
            scenario = None  # builtin: chaos-check ho zná podle ID
            if demo:
                scenario = next((s for s in DEMO_SCENARIOS if s["id"] == ref), None)
                if not scenario:
                    raise HTTPException(404, "Scénář neexistuje.")
        else:
            scenario = {k: v for k, v in ref.items() if k not in ("created_at", "saved", "last_run")}
        scenario_id = ref if isinstance(ref, str) else scenario.get("id")  # type: ignore[union-attr]

        if demo:
            try:
                checked = demo_validate(scenario)  # type: ignore[arg-type]
            except Invalid as exc:
                return invalid_response(exc)
            chaos_id = demo.start(checked["scenario"], checked["plan"])
        else:
            # Uložený test i návrh agenta jdou inline, chaos-check je znovu validuje.
            payload = {"scenario": scenario if scenario is not None else ref}
            chaos_id = remote("POST", "/api/v1/run", json=payload)["run_id"]
        web_id = str(uuid.uuid4())
        db.create_run(web_id, "chaos-check", external_id=chaos_id, scenario_id=scenario_id)
        pool.submit(follow, web_id, chaos_id)
        return {"id": web_id, "status": "running"}

    @app.get("/api/chaos/runs", dependencies=auth)
    def runs() -> list[dict[str, Any]]:
        out = []
        for r in db.list_runs("chaos-check", 30):
            full = db.get_run(r["id"]) or r
            res = full.get("result") or {}
            scn = res.get("scenario") or {}
            out.append({**r, "scenario": r.get("scenario_id") or scn.get("id") or scn.get("title"),
                        "result_status": res.get("result"), "matches_expectation": res.get("matches_expectation")})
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
