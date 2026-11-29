"""Baseline bez agenta (zadání 29. 11.): pravidla „první fail → root_cause“."""

import csv

from conftest import FIXTURES, REPO, SCENARIOS
from scrape_check import baseline


def test_test_set_is_s03_s04_s06_s08():
    assert [s["id"] for s in baseline.scenarios(SCENARIOS, "test")] == ["S03", "S04", "S06", "S08"]


def test_baseline_on_test_set():
    rows = {r["scenario"]: r for r in baseline.evaluate(SCENARIOS, FIXTURES, "test")}
    assert rows["S03"]["root_cause"] == "monitor_port_mismatch"
    assert rows["S04"]["root_cause"] == "monitor_not_selected_by_prometheus"
    assert rows["S06"]["root_cause"] == "app_not_exposing_metrics"
    # Kyverno is invisible to the rules: a guess, marked low (not a false finding with high confidence)
    assert rows["S08"]["root_cause"] == "scrape_timeout"
    assert rows["S08"]["correct"] == "false" and rows["S08"]["confidence"] == "low"
    assert sum(r["correct"] == "true" for r in rows.values()) == 3


def test_csv_has_measurement_columns(tmp_path):
    out = tmp_path / "baseline.csv"
    baseline.write_csv(baseline.evaluate(SCENARIOS, FIXTURES, "test"), out)
    header = (REPO / "docs/results/measurement.csv").read_text(encoding="utf-8").splitlines()[0]
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == header
    rows = list(csv.DictReader(lines))
    assert {r["model"] for r in rows} == {"baseline-rules"}
    assert all(r["input_tokens"] == r["output_tokens"] == r["cost_usd"] == "" for r in rows)


def test_classify_error_is_unknown():
    run = {"findings": [{"check": "service_exists", "status": "error", "message": "x", "evidence": []}]}
    assert baseline.classify(run) == ("unknown", "low")
