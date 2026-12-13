"""FastAPI aplikace: API na /api/*, sestavený frontend na / (spec 50, jeden image)."""

from __future__ import annotations

import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from . import certs, chaos, chat, clients, demo, measurement, profiles, scrape
from .config import Settings
from .db import Database

MODELS = {
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
}
DEFAULT_SETTINGS: dict[str, Any] = {
    "agent_model": "claude-haiku-5-5",
    "cert_check_interval_h": 1,
    "expiry_warn_days": 21,
}


class InvestigationIn(BaseModel):
    question: str = Field(min_length=5, max_length=2000)


class SettingsIn(BaseModel):
    agent_model: str | None = None
    cert_check_interval_h: int | None = Field(default=None, ge=0, le=168)
    expiry_warn_days: int | None = Field(default=None, ge=1, le=365)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    # Profily dat (spec 52): radar.db = ukázková, radar-<jméno>.db = další (čistá). Demo plní jen ukázkovou.
    data_profiles = profiles.Profiles(settings.db_path)
    db = Database(data_profiles.db_file(data_profiles.active))
    if settings.demo and data_profiles.active == profiles.DEFAULT and db.is_empty():
        demo.seed(db)
    # Běhy cert-check a dotazy na agenta trvají desítky sekund: běží na pozadí, UI se ptá na stav.
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="radar-job")

    app = FastAPI(title="Cluster Radar", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.db = db
    app.state.settings = settings

    # ------------------------------------------------------------------ autentizace (HTTP Basic)

    security = HTTPBasic(realm="Cluster Radar")

    def require_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
        if not settings.username or not settings.password:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Přihlášení není nastavené (Secret web-basic-auth).")
        ok_user = secrets.compare_digest(credentials.username.encode(), settings.username.encode())
        ok_pass = secrets.compare_digest(credentials.password.encode(), settings.password.encode())
        if not (ok_user and ok_pass):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Špatné jméno nebo heslo.", headers={"WWW-Authenticate": "Basic"}
            )
        return credentials.username

    auth = [Depends(require_auth)]

    # ------------------------------------------------------------------ úlohy na pozadí

    def job_investigation(inv_id: str, question: str) -> None:
        try:
            out = demo.agent_answer(question) if settings.demo else clients.ask_agent(settings, question)
            db.finish_investigation(inv_id, **out)
        except clients.ModuleError as exc:
            db.finish_investigation(inv_id, error=str(exc))
        except Exception as exc:  # noqa: BLE001
            db.finish_investigation(inv_id, error=f"Neočekávaná chyba: {type(exc).__name__}")

    def current_settings() -> dict[str, Any]:
        return {**DEFAULT_SETTINGS, **db.get_settings()}

    def agent_model() -> str:
        """Skutečný model z Agent CR (v clusteru), jinak model z Nastavení."""
        detected = None if settings.demo else clients.detect_model(settings)
        return detected or current_settings()["agent_model"]

    # ------------------------------------------------------------------ API

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/me", dependencies=auth)
    def me(user: str = Depends(require_auth)) -> dict[str, Any]:
        return {"user": user, "demo": settings.demo}

    @app.get("/api/runs", dependencies=auth)
    def list_runs(module: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return db.list_runs(module, min(limit, 200))

    @app.get("/api/runs/{run_id}", dependencies=auth)
    def get_run(run_id: str) -> dict[str, Any]:
        run = db.get_run(run_id)
        if not run:
            raise HTTPException(404, "Běh neexistuje.")
        return run

    @app.post("/api/investigations", dependencies=auth, status_code=202)
    def start_investigation(body: InvestigationIn) -> dict[str, str]:
        inv_id = str(uuid.uuid4())
        db.create_investigation(inv_id, body.question.strip(), agent_model())
        pool.submit(job_investigation, inv_id, body.question.strip())
        return {"id": inv_id, "status": "running"}

    @app.get("/api/investigations", dependencies=auth)
    def list_investigations(limit: int = 50) -> list[dict[str, Any]]:
        return db.list_investigations(min(limit, 200))

    @app.get("/api/investigations/{inv_id}", dependencies=auth)
    def get_investigation(inv_id: str) -> dict[str, Any]:
        inv = db.get_investigation(inv_id)
        if not inv:
            raise HTTPException(404, "Vyšetřování neexistuje.")
        return inv

    certs.register(app, db, settings, pool, auth, current_settings)
    chat.register(app, db, settings, pool, auth, agent_model)
    measurement.register(app, db, settings, pool, auth, lambda: current_settings()["agent_model"])
    scrape.register(app, db, settings, pool, auth)
    chaos.register(app, db, settings, pool, auth)
    profiles.register(app, db, data_profiles, auth, settings.demo, demo.seed)
    db.abort_running(profiles.STALE)  # po restartu už nic neběží (chaos výše zapsal vlastní zprávu)

    @app.get("/api/overview", dependencies=auth)
    def overview() -> dict[str, Any]:
        runs = db.list_runs("cert-check", 20)
        invs = db.list_investigations(20)
        last_run = next((db.get_run(r["id"]) for r in runs if r["status"] == "done"), None)
        targets = ((last_run or {}).get("result") or {}).get("targets", [])
        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        done_invs = [i for i in invs if i["status"] == "done"]
        activity = [
            {
                "kind": "cert-check",
                "id": r["id"],
                "at": r["started_at"],
                "status": r["status"],
                "title": "Kontrola certifikátů" + (" (plánovaná)" if r["trigger"] == "schedule" else ""),
                "summary": r["summary"],
                "error": r["error"],
            }
            for r in runs
        ] + [
            {
                "kind": "investigation",
                "id": i["id"],
                "thread_id": i.get("thread_id") or i["id"],
                "page": i.get("page"),
                "at": i["created_at"],
                "status": i["status"],
                "title": i["question"],
                "root_cause": (i["diagnosis"] or {}).get("root_cause"),
                "confidence": (i["diagnosis"] or {}).get("confidence"),
                "error": i["error"],
            }
            for i in invs
        ]
        activity.sort(key=lambda a: a["at"], reverse=True)
        return {
            "cert_check": {
                "last_run": {k: last_run[k] for k in ("id", "started_at", "finished_at", "summary")} if last_run else None,
                "targets_total": len(targets),
                "targets_ok": sum(1 for t in targets if t["status"] == "pass"),
                "targets_warn": sum(1 for t in targets if t["status"] == "warn"),
                "targets_fail": sum(1 for t in targets if t["status"] in ("fail", "error")),
                "runs_week": sum(1 for r in runs if r["started_at"] >= week_ago),
            },
            "investigations": {
                "last": done_invs[0] if done_invs else None,
                "total_week": sum(1 for i in invs if i["created_at"] >= week_ago),
                "running": sum(1 for i in invs if i["status"] == "running"),
            },
            "activity": activity[:12],
            "model": agent_model(),
            "demo": settings.demo,
        }

    @app.get("/api/status", dependencies=auth)
    def system_status() -> dict[str, Any]:
        if settings.demo:
            return {"cert_check": True, "agent": True, "radar": True, "scrape_check": True, "chaos_check": True,
                    "demo": True}
        agent_card = settings.a2a_url.rstrip("/") + "/.well-known/agent.json"
        return {
            "cert_check": clients.probe(settings.cert_check_url.rstrip("/") + "/healthz"),
            "agent": clients.probe(agent_card),
            "radar": clients.probe(settings.radar_a2a_url.rstrip("/") + "/.well-known/agent.json"),
            "scrape_check": clients.probe(settings.scrape_check_url.rstrip("/") + "/healthz"),
            "chaos_check": clients.probe(settings.chaos_check_url.rstrip("/") + "/healthz"),
            "demo": False,
        }

    @app.get("/api/settings", dependencies=auth)
    def get_settings() -> dict[str, Any]:
        return {
            "values": current_settings(),
            "models": [{"id": k, "name": v} for k, v in MODELS.items()],
            "connections": {
                "cert_check_url": settings.cert_check_url,
                "a2a_url": settings.a2a_url,
                "radar_a2a_url": settings.radar_a2a_url,
            },
        }

    @app.put("/api/settings", dependencies=auth)
    def put_settings(body: SettingsIn) -> dict[str, Any]:
        values = body.model_dump(exclude_none=True)
        if "agent_model" in values and values["agent_model"] not in MODELS:
            raise HTTPException(422, "Neznámý model.")
        db.put_settings(values)
        return get_settings()

    # ------------------------------------------------------------------ frontend (chráněný stejným heslem)
    # SPA: existující soubor vrátí, jinak index.html (routing dělá frontend). /api/* sem nepadá.

    static_root = settings.static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False, dependencies=auth)
    def frontend(path: str) -> Any:
        if path.startswith("api/"):
            raise HTTPException(404, "Nenalezeno.")
        file = (static_root / path).resolve()
        if path and file.is_file() and static_root in file.parents:
            return FileResponse(file)
        index = static_root / "index.html"
        if not index.exists():
            return JSONResponse({"detail": "Frontend není sestavený (npm run build)."}, status_code=404)
        return FileResponse(index)

    return app


def run() -> None:
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port, log_level="info")


if __name__ == "__main__":
    run()
