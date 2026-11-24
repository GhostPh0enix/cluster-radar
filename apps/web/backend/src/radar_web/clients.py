"""Volání modulů: cert-check (POST /api/v1/run) a agent přes A2A API Kagentu (JSON-RPC message/send)."""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

import httpx

from .config import Settings


class ModuleError(RuntimeError):
    """Modul nešel zavolat nebo vrátil chybu. Zpráva je pro uživatele (česky, bez tajných údajů)."""


# --------------------------------------------------------------------------- cert-check

def run_cert_check(settings: Settings) -> dict[str, Any]:
    url = f"{settings.cert_check_url.rstrip('/')}/api/v1/run"
    try:
        resp = httpx.post(url, json={}, timeout=settings.cert_check_timeout_s)
    except httpx.HTTPError as exc:
        raise ModuleError(f"cert-check není dostupný: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise ModuleError(f"cert-check vrátil HTTP {resp.status_code}")
    return add_targets(resp.json())


SEVERITY = {"error": 4, "fail": 3, "warn": 2, "pass": 1, "skip": 0}


def add_targets(run: dict[str, Any]) -> dict[str, Any]:
    """Doplní souhrn za cíl (spec 01, `targets[]`), pokud ho cert-check nevrátil."""
    if run.get("targets"):
        return run
    targets: dict[tuple, dict[str, Any]] = {}
    for f in run.get("findings", []):
        t = f.get("target") or {}
        key = (t.get("kind"), t.get("namespace"), t.get("name"), t.get("host"))
        entry = targets.setdefault(key, {"target": t, "status": "skip", "checks": {}, "failed": []})
        entry["checks"][f.get("check")] = f.get("status")
        if SEVERITY.get(f.get("status"), 0) > SEVERITY.get(entry["status"], 0):
            entry["status"] = f.get("status")
        if f.get("status") in ("fail", "error", "warn"):
            entry["failed"].append(f.get("check"))
    for entry in targets.values():
        passed = sum(1 for s in entry["checks"].values() if s == "pass")
        total = len(entry["checks"])
        entry["message"] = f"{passed}/{total} prošlo." + (
            f" Pozor: {', '.join(entry['failed'])}." if entry["failed"] else ""
        )
        del entry["failed"]
    run["targets"] = list(targets.values())
    return run


# --------------------------------------------------------------------------- agent (A2A)

def a2a_request(question: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": str(uuid.uuid4()),
                "parts": [{"kind": "text", "text": question}],
            }
        },
    }


def final_text(result: dict[str, Any]) -> str:
    texts = [
        p.get("text", "")
        for a in result.get("artifacts", [])
        for p in a.get("parts", [])
        if p.get("kind") == "text"
    ]
    if not texts:
        message = (result.get("status") or {}).get("message") or {}
        texts = [p.get("text", "") for p in message.get("parts", []) if p.get("kind") == "text"]
    return "\n".join(texts)


def parse_diagnosis(text: str) -> dict[str, Any] | None:
    """Poslední blok ```json v odpovědi (spec 40)."""
    for block in reversed(re.findall(r"```json\s*(.*?)```", text, flags=re.DOTALL)):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    return None


def tool_steps(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Volání nástrojů z historie úlohy (název a argumenty), pro zobrazení kroků agenta."""
    steps = []
    for message in result.get("history", []):
        for part in message.get("parts", []):
            data = part.get("data") or {}
            if part.get("kind") == "data" and data.get("name") and "args" in data:
                steps.append({"tool": data["name"], "args": data.get("args")})
    return steps


def ask_agent(settings: Settings, question: str) -> dict[str, Any]:
    url = settings.a2a_url.rstrip("/") + "/"
    started = time.monotonic()
    try:
        resp = httpx.post(url, json=a2a_request(question), timeout=settings.agent_timeout_s)
    except httpx.HTTPError as exc:
        raise ModuleError(f"Agent není dostupný: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise ModuleError(f"Agent vrátil HTTP {resp.status_code}")
    body = resp.json()
    if body.get("error"):
        raise ModuleError(f"Agent vrátil chybu: {str(body['error'].get('message', ''))[:300]}")
    result = body.get("result") or {}
    state = (result.get("status") or {}).get("state")
    text = final_text(result)
    if state not in (None, "completed"):
        raise ModuleError(f"Úloha agenta skončila ve stavu {state}: {text[:300]}")
    diagnosis = parse_diagnosis(text)
    steps = tool_steps(result)
    if diagnosis is not None and not diagnosis.get("steps"):
        diagnosis["steps"] = [{"n": i + 1, "tool": s["tool"], "observation": ""} for i, s in enumerate(steps)]
    return {
        "answer": text,
        "diagnosis": diagnosis,
        "tool_calls": len(steps),
        "duration_s": round(time.monotonic() - started, 1),
    }


def probe(url: str, timeout: float = 2.0) -> bool:
    """Rychlá kontrola dostupnosti služby (pro přehled stavu)."""
    try:
        httpx.get(url, timeout=timeout)
        return True
    except httpx.HTTPError:
        return False
