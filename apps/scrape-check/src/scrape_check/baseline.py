"""Baseline without the agent: fixed rules "first fail -> root_cause" (zadání 29. 11., proposal cíl 4).

Runs scrape-check on the fixtures of each scenario and maps the result to a root cause with simple rules,
the way an administrator would without further investigation. Output: CSV with the columns of
docs/results/measurement.csv (model = baseline-rules, tokens and cost empty).

The rules cannot tell apart S07 (NetworkPolicy), S08 (Kyverno) and S09 (slow app): all three end with
SC7 "context deadline exceeded". The rule guesses `scrape_timeout` with confidence `low`.
"""

import csv
import re
import time
from pathlib import Path

from . import runner
from .config import Config
from .fixtures import FixtureKube, FixturePrometheus
from .checks import MSG_NO_MONITOR, MSG_SELECTOR_MISMATCH

MODEL = "baseline-rules"
COLUMNS = ["scenario", "run", "model", "expected", "root_cause", "correct", "confidence", "duration_s",
           "tool_calls", "input_tokens", "output_tokens", "cost_usd"]
_QUESTION = re.compile(r"služby\s+(\S+)\s+v namespace\s+(\S+)")


def classify(run_result: dict) -> tuple[str, str]:
    """(root_cause, confidence) from the first failed check. Deterministic, no extra data sources."""
    findings = {f["check"]: f for f in run_result["findings"]}
    first = next((f for f in run_result["findings"] if f["status"] in ("fail", "error")), None)
    if first is None:
        return "no_problem", "high"
    if first["status"] == "error":
        return "unknown", "low"
    check, msg = first["check"], first["message"]
    if check == "service_exists":
        return "service_not_found", "high"
    if check == "endpoints_ready":
        return "no_endpoints", "high"
    if check == "scrape_config_present":
        if MSG_SELECTOR_MISMATCH in msg:
            return "monitor_selector_mismatch", "high"
        if MSG_NO_MONITOR in msg:
            return "no_scrape_config", "high"
        return "unknown", "low"
    if check == "scrape_port_match":
        return "monitor_port_mismatch", "high"
    if check == "selected_by_prometheus":
        return "monitor_not_selected_by_prometheus", "high"
    if check == "target_healthy":
        err = " ".join(e["result"] for e in findings[check]["evidence"]).lower()
        if "404" in err:
            return "wrong_metrics_path", "high"
        if "connection refused" in err:
            return "app_not_exposing_metrics", "high"
        if "deadline exceeded" in err or "timeout" in err:
            # NetworkPolicy, Kyverno or a slow app look the same here. Guess, do not claim.
            return "scrape_timeout", "low"
        return "unknown", "low"
    return "unknown", "low"  # target_active, series_present: config looks fine, cause not visible


def read_expected(path: Path) -> dict:
    """expected.yaml has flat `key: value` lines; no YAML dependency needed."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip().strip('"')
    return out


def scenarios(scenarios_dir: Path, set_name: str) -> list[dict]:
    out = []
    for p in sorted(scenarios_dir.glob("S[0-9][0-9]-*/expected.yaml")):
        e = read_expected(p)
        if e.get("set") != set_name:
            continue
        m = _QUESTION.search(e.get("question", ""))
        if not m:
            raise ValueError(f"{p}: question neobsahuje službu a namespace")
        e["service"], e["namespace"] = m.group(1), m.group(2).rstrip("?.")
        out.append(e)
    return out


def evaluate(scenarios_dir: Path, fixtures_dir: Path, set_name: str = "test", cfg: Config | None = None) -> list[dict]:
    cfg = cfg or Config()
    rows = []
    for e in scenarios(scenarios_dir, set_name):
        kube, prom = FixtureKube(fixtures_dir), FixturePrometheus(fixtures_dir)
        t0 = time.monotonic()
        result = runner.run(cfg, kube, prom, e["namespace"], e["service"])
        rc, conf = classify(result)
        rows.append({
            "scenario": e["id"], "run": 1, "model": MODEL, "expected": e["root_cause"], "root_cause": rc,
            "correct": str(rc == e["root_cause"]).lower(), "confidence": conf,
            "duration_s": round(time.monotonic() - t0, 3), "tool_calls": "",
            "input_tokens": "", "output_tokens": "", "cost_usd": "",
            "_first_fail": runner.first_fail(result),
        })
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
