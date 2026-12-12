"""Chat s agentem na stránkách webu (spec 51).

Každá zpráva je jedno vyšetřování v tabulce `investigations` (sloupce `page`, `thread_id`, `context_json`, `agent`),
takže historie na stránce Agent ukazuje dotazy i chaty. Navazující dotaz ve vlákně jde agentovi se stejným
A2A `contextId`, který agent vrátil v první odpovědi.
"""

from __future__ import annotations

import uuid
from concurrent.futures import Executor
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import clients, demo
from .config import Settings
from .db import Database

AGENTS = ("radar", "scrape-investigator")


class ChatIn(BaseModel):
    page: str = Field(default="agent", pattern="^(certifikaty|metriky|porucha|agent)$")
    context: dict[str, Any] | None = None
    message: str = Field(min_length=2, max_length=2000)
    thread_id: str | None = Field(default=None, max_length=64)
    # „Proč?“ ve Sběru metrik a měřicí sada jdou dál na scrape-investigator (měřený agent, spec 40).
    agent: str = Field(default="radar", pattern="^(radar|scrape-investigator)$")


def chat_view(inv: dict[str, Any]) -> dict[str, Any]:
    """Tvar jako GET /api/investigations/{id} + thread_id, page, context a kroky (průběžné nebo z diagnózy)."""
    out = dict(inv)
    diagnosis = out.get("diagnosis") or {}
    out["thread_id"] = out.get("thread_id") or out["id"]
    out["agent"] = out.get("agent") or "scrape-investigator"
    out["context"] = out.pop("context_json", None)
    out["steps"] = diagnosis.get("steps") or out.get("steps") or []
    # Návrh testu řízené poruchy (spec 61): scénář tak, jak ho agent poslal, validuje až web/chaos-check.
    out["chaos_proposal"] = diagnosis.get("chaos_proposal")
    out.pop("a2a_context_id", None)
    return out


def register(app: FastAPI, db: Database, settings: Settings, pool: Executor, auth: list,
             agent_model: Callable[[], str]) -> None:
    def job(inv_id: str, body: ChatIn, context_id: str | None) -> None:
        try:
            if settings.demo:
                out = demo.chat_answer(body.message, body.context, lambda steps: db.set_investigation_steps(inv_id, steps))
            elif body.agent == "radar":
                text = clients.chat_text(body.page, body.context, body.message)
                out = clients.ask_agent(settings, text, url=settings.radar_a2a_url, context_id=context_id)
            else:
                out = clients.ask_agent(settings, body.message, context_id=context_id)
            db.finish_investigation(inv_id, **out)
        except clients.ModuleError as exc:
            db.finish_investigation(inv_id, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - chyba se ukáže v UI
            db.finish_investigation(inv_id, error=f"Neočekávaná chyba: {type(exc).__name__}")

    @app.post("/api/chat", dependencies=auth, status_code=202)
    def send(body: ChatIn) -> dict[str, Any]:
        context_id = None
        if body.thread_id:
            history = db.thread_messages(body.thread_id)
            if not history:
                raise HTTPException(404, "Vlákno neexistuje.")
            if any(m["status"] == "running" for m in history):
                raise HTTPException(409, "Agent ještě odpovídá na předchozí dotaz.")
            # Vlákno zůstává u svého agenta (starší záznamy bez agenta = scrape-investigator).
            body.agent = history[0].get("agent") or "scrape-investigator"
            context_id = next((m["a2a_context_id"] for m in reversed(history) if m.get("a2a_context_id")), None)
        thread_id = body.thread_id or str(uuid.uuid4())
        inv_id = str(uuid.uuid4())
        db.create_investigation(
            inv_id, body.message.strip(), agent_model(), agent=body.agent, page=body.page,
            thread_id=thread_id, context=body.context,
        )
        pool.submit(job, inv_id, body, context_id)
        return {"id": inv_id, "thread_id": thread_id, "status": "running"}

    @app.get("/api/chat", dependencies=auth)
    def list_chat(thread_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """S `thread_id` zprávy vlákna (nejstarší první), bez něj seznam vláken (nejnovější první)."""
        if thread_id:
            return [chat_view(m) for m in db.thread_messages(thread_id)]
        return db.list_threads(min(limit, 200))

    @app.get("/api/chat/{msg_id}", dependencies=auth)
    def get_message(msg_id: str) -> dict[str, Any]:
        inv = db.get_investigation(msg_id)
        if not inv or inv.get("measurement_id"):
            raise HTTPException(404, "Zpráva neexistuje.")
        return chat_view(inv)
