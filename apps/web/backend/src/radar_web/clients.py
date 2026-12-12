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

def _cert_check(settings: Settings, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
    url = f"{settings.cert_check_url.rstrip('/')}{path}"
    try:
        resp = httpx.request(method, url, json=body, timeout=settings.cert_check_timeout_s)
    except httpx.HTTPError as exc:
        raise ModuleError(f"cert-check není dostupný: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise ModuleError(f"cert-check vrátil HTTP {resp.status_code} ({path})")
    return resp.json()


def run_cert_check(settings: Settings, hosts: list[str] | None = None) -> dict[str, Any]:
    """`POST /api/v1/run`, volitelně jen pro dané hosty (spec 21)."""
    return _cert_check(settings, "POST", "/api/v1/run", {"hosts": hosts} if hosts is not None else {})


def cert_targets(settings: Settings) -> list[dict[str, Any]]:
    """Hosty z Ingress a Gateway v clusteru (`GET /api/v1/targets`, spec 21)."""
    return _cert_check(settings, "GET", "/api/v1/targets").get("targets", [])


def cert_check_host(settings: Settings, host: str, port: int = 443) -> dict[str, Any]:
    """Kontrola jednoho hostu, i mimo cluster (`POST /api/v1/check-host`, spec 21)."""
    return _cert_check(settings, "POST", "/api/v1/check-host", {"host": host, "port": port})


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

def a2a_request(question: str, context_id: str | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {
        "role": "user",
        "messageId": str(uuid.uuid4()),
        "parts": [{"kind": "text", "text": question}],
    }
    if context_id:
        # Navazující dotaz: stejný A2A contextId = agent vidí předchozí zprávy vlákna (spec 51).
        message["contextId"] = context_id
    return {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {"message": message},
    }


MAX_CONTEXT_CHARS = 4000


def chat_text(page: str, context: dict[str, Any] | None, message: str) -> str:
    """Zpráva pro agenta radar podle spec 42: [kontext] stránka + výřez dat, [dotaz]."""
    lines = ["[kontext]", f"stránka: {page}"]
    if context:
        data = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        if len(data) > MAX_CONTEXT_CHARS:
            data = data[:MAX_CONTEXT_CHARS] + "…(zkráceno)"
        lines.append(f"data: {data}")
    lines += ["[dotaz]", message]
    return "\n".join(lines)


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


def ask_agent(
    settings: Settings, question: str, *, url: str | None = None, context_id: str | None = None
) -> dict[str, Any]:
    """Jeden dotaz přes A2A `message/send`. Výchozí agent je scrape-investigator (měření), chat posílá `url` radaru."""
    url = (url or settings.a2a_url).rstrip("/") + "/"
    started = time.monotonic()
    try:
        resp = httpx.post(url, json=a2a_request(question, context_id), timeout=settings.agent_timeout_s)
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
    tokens_in, tokens_out = token_usage(result)
    return {
        "answer": text,
        "diagnosis": diagnosis,
        "tool_calls": len(steps),
        "duration_s": round(time.monotonic() - started, 1),
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "a2a_context_id": result.get("contextId"),
    }


def token_usage(result: dict[str, Any]) -> tuple[int | None, int | None]:
    """Součet tokenů přes všechna volání modelu v běhu (jako scenarios/measure.py).

    Kagent 0.10: každá zpráva agenta v historii nese `adk_usage_metadata` jednoho volání modelu,
    metadata úlohy jen poslední volání. Prompt caching se nerozlišuje.
    """
    keys = ("adk_usage_metadata", "kagent_usage_metadata")
    prompt = candidates = 0
    found = False
    for message in result.get("history", []):
        metadata = message.get("metadata") or {}
        for key in keys:
            usage = metadata.get(key)
            if usage:
                found = True
                prompt += usage.get("promptTokenCount", 0) or 0
                candidates += usage.get("candidatesTokenCount", 0) or 0
                break
    if found:
        return prompt, candidates
    metadata = result.get("metadata") or {}
    for key in keys:
        usage = metadata.get(key)
        if usage:
            return usage.get("promptTokenCount"), usage.get("candidatesTokenCount")
    return None, None


SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


def detect_model(settings: Settings) -> str | None:
    """Model agenta z Agent CR -> ModelConfig (Kubernetes API, token ServiceAccountu).

    Vrátí None mimo cluster nebo bez práv (pak se použije model z Nastavení).
    """
    try:
        with open(f"{SA_DIR}/token", encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError:
        return None
    base = "https://kubernetes.default.svc/apis/kagent.dev/v1alpha2/namespaces/" + settings.agent_namespace
    try:
        with httpx.Client(verify=f"{SA_DIR}/ca.crt", headers={"Authorization": f"Bearer {token}"}, timeout=5) as k8s:
            agent = k8s.get(f"{base}/agents/{settings.agent_name}").raise_for_status().json()
            mc_name = (agent.get("spec", {}).get("declarative") or {}).get("modelConfig")
            if not mc_name:
                return None
            mc = k8s.get(f"{base}/modelconfigs/{mc_name}").raise_for_status().json()
            return mc.get("spec", {}).get("model")
    except (httpx.HTTPError, ValueError):
        return None


def probe(url: str, timeout: float = 2.0) -> bool:
    """Rychlá kontrola dostupnosti služby (pro přehled stavu)."""
    try:
        httpx.get(url, timeout=timeout)
        return True
    except httpx.HTTPError:
        return False
