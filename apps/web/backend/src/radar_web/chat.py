"""Chat s agentem na stránkách webu (spec 51).

Každá zpráva je jedno vyšetřování v tabulce `investigations` (sloupce `page`, `thread_id`, `context_json`, `agent`),
takže historie na stránce Agent ukazuje dotazy i chaty. Navazující dotaz ve vlákně jde agentovi se stejným
A2A `contextId`, který agent vrátil v první odpovědi.

Když odpověď agenta radar jmenuje doménu (subject.host u certifikátů) nebo službu (subject namespace + name
u metrik), kterou zatím nikdo nesleduje, web ji po dokončení odpovědi sám přidá do sledovaných a spustí kontrolu
(spec 52). Funguje i se zavřeným panelem, přidané položky vrací `auto_added`.
"""

from __future__ import annotations

import uuid
from concurrent.futures import Executor
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import certs, clients, demo, scrape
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


def auto_add(db: Database, app: FastAPI, page: str, diagnosis: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Přidá do sledovaných doménu nebo službu z diagnózy (subject), pokud se ještě nesleduje, a spustí kontrolu."""
    diagnosis = diagnosis or {}
    subject = diagnosis.get("subject") or {}
    topic = diagnosis.get("topic")
    if not isinstance(subject, dict):
        return []
    added: list[dict[str, Any]] = []
    host = subject.get("host")
    if isinstance(host, str) and host and (page == "certifikaty" or topic == "certificates"):
        norm = certs.normalize_host(host)
        watched = {w["host"] for w in db.list_watched()}
        if norm and norm[0] not in watched and len(watched) < certs.MAX_WATCHED and db.add_watched([norm], "chat"):
            start = getattr(app.state, "cert_start", None)
            added.append({"kind": "host", "host": norm[0], "run_id": start("chat") if start else None})
    ns, name = subject.get("namespace"), subject.get("name")
    if isinstance(ns, str) and isinstance(name, str) and topic == "metrics":
        norm_svc = scrape.normalize_service(f"{ns}/{name}")
        watched_svc = {(w["namespace"], w["service"]) for w in db.list_watched_services()}
        if (norm_svc and norm_svc not in watched_svc and len(watched_svc) < scrape.MAX_SERVICES
                and db.add_watched_services([norm_svc], "chat")):
            start = getattr(app.state, "scrape_start", None)
            added.append({"kind": "service", "namespace": norm_svc[0], "service": norm_svc[1],
                          "run_id": start("chat") if start else None})
    return added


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
    out["auto_added"] = out.get("auto_added") or []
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
            if body.agent == "radar":
                # Před dokončením zprávy: kdo uvidí odpověď, vidí i co se přidalo.
                try:
                    added = auto_add(db, app, body.page, out.get("diagnosis"))
                    if added:
                        db.set_auto_added(inv_id, added)
                except Exception:  # noqa: BLE001 - odpověď agenta se ukáže i bez přidání
                    pass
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

    def view(inv: dict[str, Any]) -> dict[str, Any]:
        """chat_view + u každé přidané položky `watched` (jestli se pořád sleduje, po „Vrátit“ false)."""
        out = chat_view(inv)
        if out["auto_added"]:
            hosts = {w["host"] for w in db.list_watched()}
            services = {(w["namespace"], w["service"]) for w in db.list_watched_services()}
            for item in out["auto_added"]:
                item["watched"] = (item.get("host") in hosts if item.get("kind") == "host"
                                   else (item.get("namespace"), item.get("service")) in services)
        return out

    @app.get("/api/chat", dependencies=auth)
    def list_chat(thread_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """S `thread_id` zprávy vlákna (nejstarší první), bez něj seznam vláken (nejnovější první)."""
        if thread_id:
            return [view(m) for m in db.thread_messages(thread_id)]
        return db.list_threads(min(limit, 200))

    @app.get("/api/chat/{msg_id}", dependencies=auth)
    def get_message(msg_id: str) -> dict[str, Any]:
        inv = db.get_investigation(msg_id)
        if not inv or inv.get("measurement_id"):
            raise HTTPException(404, "Zpráva neexistuje.")
        return view(inv)
