#!/usr/bin/env python3
"""Měření agenta scrape-investigator na scénářích poruch (spec 31).

Pro každý scénář pošle agentovi `question` z expected.yaml (beze změny) přes A2A,
z odpovědi vytáhne JSON diagnózy (spec 01) a zapíše řádek do CSV:

    scenario, run, model, expected, root_cause, correct, confidence,
    duration_s, tool_calls, input_tokens, output_tokens, cost_usd

Jen standardní knihovna (Python 3.12). Spouští se tam, kde funguje kubectl
na cílový cluster (např. jump server), nebo s --a2a-url přes port-forward.

Příklady:
    # sada test, 3 běhy, model zjistí z Agent CR v clusteru (spec 31)
    python3 scenarios/measure.py --set test --runs 3 --price-in 3 --price-out 15

    # ladění: dev sada, 1 běh
    python3 scenarios/measure.py --set dev --out docs/results/dev-haiku.csv

    # přes port-forward místo API serveru
    kubectl -n kagent port-forward svc/kagent-controller 8083:8083 &
    python3 scenarios/measure.py --scenarios S07 --a2a-url http://127.0.0.1:8083

Model se mění v Gitu (agent/agent.yaml, declarative.modelConfig), ne tímto skriptem:
agenta spravuje ArgoCD se selfHeal a ruční patch by vrátil.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

SCENARIOS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCENARIOS_DIR.parent
DEFAULT_OUT = REPO_ROOT / "docs" / "results" / "measurement.csv"

CSV_COLUMNS = [
    "scenario", "run", "model", "expected", "root_cause", "correct", "confidence",
    "duration_s", "tool_calls", "input_tokens", "output_tokens", "cost_usd",
]

# Povolené hodnoty root_cause (spec 01).
ROOT_CAUSES = {
    "service_not_found", "no_endpoints", "no_scrape_config", "monitor_selector_mismatch",
    "monitor_port_mismatch", "monitor_not_selected_by_prometheus", "wrong_metrics_path",
    "app_not_exposing_metrics", "network_policy_drop", "kyverno_policy", "scrape_timeout",
    "no_problem", "unknown",
}


# --------------------------------------------------------------------------- scénáře

def read_expected(path: Path) -> dict[str, str]:
    """Načte plochý expected.yaml (klíč: hodnota) bez závislosti na PyYAML."""
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key.strip()] = value
    return data


def load_scenarios() -> list[dict[str, str]]:
    scenarios = []
    for expected_file in sorted(SCENARIOS_DIR.glob("S*/expected.yaml")):
        scenarios.append(read_expected(expected_file))
    return scenarios


# --------------------------------------------------------------------------- A2A

def a2a_request(question: str) -> dict:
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


def send_via_kubectl(body: dict, namespace: str, agent: str, timeout_s: int) -> dict:
    """POST přes API server (service proxy). Nepotřebuje port-forward."""
    path = (f"/api/v1/namespaces/{namespace}/services/kagent-controller:8083/proxy"
            f"/api/a2a/{namespace}/{agent}/")
    proc = subprocess.run(
        ["kubectl", "create", f"--request-timeout={timeout_s}s", "--raw", path, "-f", "-"],
        input=json.dumps(body, ensure_ascii=False), capture_output=True, text=True,
        encoding="utf-8", timeout=timeout_s + 30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"kubectl: {proc.stderr.strip()[:500]}")
    return json.loads(proc.stdout)


def send_via_http(body: dict, base_url: str, namespace: str, agent: str, timeout_s: int) -> dict:
    url = f"{base_url.rstrip('/')}/api/a2a/{namespace}/{agent}/"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


# --------------------------------------------------------------------------- vyhodnocení

def final_text(result: dict) -> str:
    """Text odpovědi agenta: artefakty, jinak zpráva ve stavu úlohy."""
    texts = [p.get("text", "") for a in result.get("artifacts", []) for p in a.get("parts", [])
             if p.get("kind") == "text"]
    if not texts:
        message = (result.get("status") or {}).get("message") or {}
        texts = [p.get("text", "") for p in message.get("parts", []) if p.get("kind") == "text"]
    return "\n".join(texts)


def parse_diagnosis(text: str) -> dict | None:
    """Poslední blok ```json ... ``` v odpovědi (spec 40: diagnóza je poslední blok)."""
    blocks = re.findall(r"```json\s*(.*?)```", text, flags=re.DOTALL)
    for block in reversed(blocks):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    return None


def count_tool_calls(result: dict) -> int:
    calls = 0
    for message in result.get("history", []):
        for part in message.get("parts", []):
            data = part.get("data") or {}
            if part.get("kind") == "data" and "args" in data and data.get("name"):
                calls += 1
    return calls


def token_usage(result: dict) -> tuple[int | None, int | None]:
    """Součet tokenů ze všech zpráv historie, které nesou usage metadata.

    Kagent 0.10 dává `adk_usage_metadata` do metadat úlohy (jen poslední volání modelu)
    a do každé zprávy agenta (jedno volání modelu = jedna zpráva). Ověřeno 24. 11. 2026:
    součet přes historii = všechna volání běhu. Pokud zprávy usage nemají, vrátí hodnotu
    z metadat úlohy. Prompt caching součet nerozlišuje, zdroj pravdy je Anthropic Console.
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


def cost_usd(tokens_in: int | None, tokens_out: int | None,
             price_in: float | None, price_out: float | None) -> str:
    if None in (tokens_in, tokens_out, price_in, price_out):
        return ""
    return f"{tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out:.4f}"


# --------------------------------------------------------------------------- model

def detect_model(namespace: str, agent: str) -> str:
    """Model z Agent CR -> ModelConfig (spec.model). Prázdné, pokud kubectl nejde."""
    def kubectl_get(args: list[str]) -> str:
        proc = subprocess.run(["kubectl", "-n", namespace, "get", *args],
                              capture_output=True, text=True)
        return proc.stdout.strip() if proc.returncode == 0 else ""

    config = kubectl_get(["agent", agent, "-o", "jsonpath={.spec.declarative.modelConfig}"])
    if not config:
        return ""
    return kubectl_get(["modelconfig", config, "-o", "jsonpath={.spec.model}"]) or config


# --------------------------------------------------------------------------- hlavní běh

def main() -> int:
    parser = argparse.ArgumentParser(description="Měření agenta na scénářích (spec 31).")
    parser.add_argument("--set", choices=["dev", "test", "all"], default="test",
                        help="sada scénářů (výchozí test)")
    parser.add_argument("--scenarios", help="konkrétní ID, např. S07,S08 (přebije --set)")
    parser.add_argument("--runs", type=int, default=None,
                        help="počet běhů na scénář (výchozí: test 3, jinak 1)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="CSV (připisuje se)")
    parser.add_argument("--raw-dir", type=Path, help="kam uložit surové A2A odpovědi (JSON)")
    parser.add_argument("--namespace", default="kagent")
    parser.add_argument("--agent", default="scrape-investigator")
    parser.add_argument("--a2a-url", help="přímá URL kagent-controlleru (port-forward)")
    parser.add_argument("--model", help="název modelu do CSV (jinak z Agent CR)")
    parser.add_argument("--price-in", type=float, help="USD za 1M vstupních tokenů")
    parser.add_argument("--price-out", type=float, help="USD za 1M výstupních tokenů")
    parser.add_argument("--timeout", type=int, default=400, help="timeout jednoho běhu v s")
    parser.add_argument("--pause", type=float, default=5.0, help="pauza mezi běhy v s")
    args = parser.parse_args()

    scenarios = load_scenarios()
    if args.scenarios:
        wanted = {s.strip().upper() for s in args.scenarios.split(",")}
        scenarios = [s for s in scenarios if s["id"] in wanted]
    elif args.set != "all":
        scenarios = [s for s in scenarios if s.get("set") == args.set]
    if not scenarios:
        print("Žádný scénář neodpovídá výběru.", file=sys.stderr)
        return 2
    runs = args.runs or (3 if args.set == "test" and not args.scenarios else 1)

    model = args.model or detect_model(args.namespace, args.agent) or "unknown"
    print(f"Model: {model}, scénáře: {', '.join(s['id'] for s in scenarios)}, běhy: {runs}",
          file=sys.stderr)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_header = not args.out.exists() or args.out.stat().st_size == 0
    if args.raw_dir:
        args.raw_dir.mkdir(parents=True, exist_ok=True)

    correct_total = 0
    rows_total = 0
    with args.out.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        if write_header:
            writer.writeheader()

        for scenario in scenarios:
            for run in range(1, runs + 1):
                body = a2a_request(scenario["question"])
                started = time.monotonic()
                error = ""
                result: dict = {}
                try:
                    if args.a2a_url:
                        response = send_via_http(body, args.a2a_url, args.namespace,
                                                 args.agent, args.timeout)
                    else:
                        response = send_via_kubectl(body, args.namespace, args.agent,
                                                    args.timeout)
                    if "error" in response:
                        error = json.dumps(response["error"], ensure_ascii=False)[:300]
                    result = response.get("result") or {}
                except Exception as exc:  # běh se zapíše jako unknown, měření pokračuje
                    error = str(exc)[:300]
                duration = round(time.monotonic() - started, 1)

                if args.raw_dir and result:
                    raw_file = args.raw_dir / f"{scenario['id']}-run{run}-{int(time.time())}.json"
                    raw_file.write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                        encoding="utf-8")

                state = (result.get("status") or {}).get("state", "")
                diagnosis = parse_diagnosis(final_text(result)) if result else None
                root_cause = (diagnosis or {}).get("root_cause", "unknown")
                if root_cause not in ROOT_CAUSES:
                    root_cause = "unknown"
                confidence = (diagnosis or {}).get("confidence", "")
                tokens_in, tokens_out = token_usage(result)
                correct = root_cause == scenario["root_cause"]

                writer.writerow({
                    "scenario": scenario["id"],
                    "run": run,
                    "model": model,
                    "expected": scenario["root_cause"],
                    "root_cause": root_cause,
                    "correct": str(correct).lower(),
                    "confidence": confidence,
                    "duration_s": duration,
                    "tool_calls": count_tool_calls(result),
                    "input_tokens": "" if tokens_in is None else tokens_in,
                    "output_tokens": "" if tokens_out is None else tokens_out,
                    "cost_usd": cost_usd(tokens_in, tokens_out, args.price_in, args.price_out),
                })
                handle.flush()

                rows_total += 1
                correct_total += correct
                status = "OK " if correct else "BAD"
                detail = error or (f"state={state}" if state != "completed" else "")
                print(f"{status} {scenario['id']} run {run}: {root_cause} ({confidence}) "
                      f"{duration}s {detail}".rstrip(), file=sys.stderr)
                time.sleep(args.pause)

    print(f"Správně {correct_total}/{rows_total}. CSV: {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
