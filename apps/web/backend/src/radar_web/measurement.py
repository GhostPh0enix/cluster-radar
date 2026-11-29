"""Měření agenta na scénářích S00–S10 z webu (stejné jako scenarios/measure.py, spec 31).

Kdokoli s heslem k webu změří agenta bez přístupu do clusteru. Běží vždy jen jedno měření,
scénáře jdou za sebou (agent má jednu instanci). Každý běh je i vyšetřování v DB (detail odpovědi).
"""

from __future__ import annotations

import csv
import io
import time
import uuid
from concurrent.futures import Executor
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import clients, demo
from .config import Settings
from .db import Database

# Scénáře podle scenarios/Sxx-*/expected.yaml (spec 31). Otázka se agentovi posílá beze změny.
SCENARIOS: list[dict[str, str]] = [
    {"id": "S00", "set": "dev", "root_cause": "no_problem"},
    {"id": "S01", "set": "dev", "root_cause": "no_scrape_config"},
    {"id": "S02", "set": "dev", "root_cause": "monitor_selector_mismatch"},
    {"id": "S03", "set": "test", "root_cause": "monitor_port_mismatch"},
    {"id": "S04", "set": "test", "root_cause": "monitor_not_selected_by_prometheus"},
    {"id": "S05", "set": "dev", "root_cause": "wrong_metrics_path"},
    {"id": "S06", "set": "test", "root_cause": "app_not_exposing_metrics"},
    {"id": "S07", "set": "dev", "root_cause": "network_policy_drop"},
    {"id": "S08", "set": "test", "root_cause": "kyverno_policy"},
    {"id": "S09", "set": "dev", "root_cause": "scrape_timeout"},
    {"id": "S10", "set": "dev", "root_cause": "no_endpoints"},
]
BY_ID = {s["id"]: s for s in SCENARIOS}


def question(scenario_id: str) -> str:
    return f"Ze služby podinfo v namespace scn-{scenario_id[1:]} nechodí metriky. Proč?"


# USD za 1M tokenů (vstup, výstup), ceník Anthropic API k 11/2026. Haiku 5.5 do 100K tokenů promptu.
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}
# Odhad ceny jednoho běhu pro potvrzení v UI (z měření 23.–24. 11.: ~25–60K vstupních tokenů na běh).
EST_RUN_USD = {"claude-haiku-5-5": 0.01, "claude-sonnet-5-5": 0.10}
CSV_COLUMNS = [
    "scenario", "run", "model", "expected", "root_cause", "correct", "confidence",
    "duration_s", "tool_calls", "input_tokens", "output_tokens", "cost_usd",
]


def cost(model: str | None, tokens_in: int | None, tokens_out: int | None) -> float | None:
    price = PRICES.get(model or "")
    if not price or tokens_in is None or tokens_out is None:
        return None
    return round(tokens_in / 1e6 * price[0] + tokens_out / 1e6 * price[1], 4)


class MeasurementIn(BaseModel):
    scenario_set: str = Field(default="dev", pattern="^(dev|test|all|custom)$")
    scenarios: list[str] | None = None  # pro custom
    runs: int = Field(default=1, ge=1, le=3)


def summarize(m: dict[str, Any]) -> dict[str, Any]:
    rows = [r for r in m.get("rows", []) if not r.get("error")]
    durations = [r["duration_s"] for r in rows if r.get("duration_s") is not None]
    costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
    return {
        "evaluated": len(rows),
        "correct": sum(1 for r in rows if r.get("correct")),
        "false_findings": sum(1 for r in rows if not r.get("correct") and r.get("confidence") == "high"),
        "errors": sum(1 for r in m.get("rows", []) if r.get("error")),
        "avg_duration_s": round(sum(durations) / len(durations), 1) if durations else None,
        "total_cost_usd": round(sum(costs), 4) if costs else None,
        "avg_cost_usd": round(sum(costs) / len(costs), 4) if costs else None,
    }


def register(
    app: FastAPI,
    db: Database,
    settings: Settings,
    pool: Executor,
    auth: list,
    fallback_model: Callable[[], str],
) -> None:
    def current_model() -> str:
        if settings.demo:
            return fallback_model()
        return clients.detect_model(settings) or fallback_model()

    def job(m_id: str, ids: list[str], runs: int, model: str) -> None:
        seq = 0
        try:
            for run in range(1, runs + 1):
                for sid in ids:
                    if (db.get_measurement(m_id) or {}).get("status") == "cancelling":
                        db.set_measurement_status(m_id, "cancelled")
                        return
                    seq += 1
                    expected = BY_ID[sid]["root_cause"]
                    inv_id = str(uuid.uuid4())
                    q = question(sid)
                    db.create_investigation(inv_id, q, model, measurement_id=m_id)
                    row: dict[str, Any] = {"scenario": sid, "run": run, "expected": expected, "investigation_id": inv_id}
                    try:
                        out = demo.measure_answer(expected) if settings.demo else clients.ask_agent(settings, q)
                        db.finish_investigation(inv_id, **out)
                        diag = out.get("diagnosis") or {}
                        rc = diag.get("root_cause") or "unknown"
                        row.update(
                            root_cause=rc,
                            correct=int(rc == expected),
                            confidence=diag.get("confidence"),
                            duration_s=out.get("duration_s"),
                            tool_calls=out.get("tool_calls"),
                            input_tokens=out.get("input_tokens"),
                            output_tokens=out.get("output_tokens"),
                            cost_usd=cost(model, out.get("input_tokens"), out.get("output_tokens")),
                        )
                    except clients.ModuleError as exc:
                        db.finish_investigation(inv_id, error=str(exc))
                        row.update(root_cause="unknown", correct=0, error=str(exc))
                    db.add_measurement_row(m_id, seq, row)
                    if not settings.demo:
                        time.sleep(5)  # stejná pauza jako measure.py
            db.set_measurement_status(m_id, "done")
        except Exception as exc:  # noqa: BLE001 - chyba se ukáže v UI
            db.set_measurement_status(m_id, "error", error=f"Neočekávaná chyba: {type(exc).__name__}")

    @app.get("/api/measurements/config", dependencies=auth)
    def config() -> dict[str, Any]:
        model = current_model()
        return {
            "model": model,
            "est_run_usd": EST_RUN_USD.get(model),
            "sets": {
                "dev": [s["id"] for s in SCENARIOS if s["set"] == "dev"],
                "test": [s["id"] for s in SCENARIOS if s["set"] == "test"],
                "all": [s["id"] for s in SCENARIOS],
            },
            "running": db.running_measurement(),
        }

    @app.post("/api/measurements", dependencies=auth, status_code=202)
    def start(body: MeasurementIn) -> dict[str, Any]:
        if db.running_measurement():
            raise HTTPException(409, "Už běží jiné měření. Počkejte na konec nebo ho zrušte.")
        if body.scenario_set == "custom":
            ids = [i for i in (body.scenarios or []) if i in BY_ID]
        elif body.scenario_set == "all":
            ids = [s["id"] for s in SCENARIOS]
        else:
            ids = [s["id"] for s in SCENARIOS if s["set"] == body.scenario_set]
        if not ids:
            raise HTTPException(422, "Žádný platný scénář.")
        model = current_model()
        m_id = str(uuid.uuid4())
        db.create_measurement(m_id, body.scenario_set, ids, body.runs, model)
        pool.submit(job, m_id, ids, body.runs, model)
        return {"id": m_id, "status": "running", "total": len(ids) * body.runs, "model": model}

    @app.get("/api/measurements", dependencies=auth)
    def list_() -> list[dict[str, Any]]:
        out = []
        for m in db.list_measurements():
            full = db.get_measurement(m["id"]) or m
            out.append({**m, "summary": summarize(full)})
        return out

    @app.get("/api/measurements/{m_id}", dependencies=auth)
    def get(m_id: str) -> dict[str, Any]:
        m = db.get_measurement(m_id)
        if not m:
            raise HTTPException(404, "Měření neexistuje.")
        return {**m, "summary": summarize(m)}

    @app.post("/api/measurements/{m_id}/cancel", dependencies=auth)
    def cancel(m_id: str) -> dict[str, str]:
        m = db.get_measurement(m_id)
        if not m:
            raise HTTPException(404, "Měření neexistuje.")
        if m["status"] == "running":
            db.set_measurement_status(m_id, "cancelling")
        return {"status": "cancelling"}

    @app.get("/api/measurements/{m_id}/csv", dependencies=auth)
    def csv_export(m_id: str) -> Response:
        m = db.get_measurement(m_id)
        if not m:
            raise HTTPException(404, "Měření neexistuje.")
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for r in m["rows"]:
            writer.writerow({**r, "model": m["model"], "correct": "true" if r.get("correct") else "false"})
        name = f"measurement-{m['scenario_set']}-{m['created_at'][:10]}.csv"
        return Response(
            buf.getvalue(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
