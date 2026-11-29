"""Spec 30 „Testy“: SC1–SC8 na fixtures S00–S10 (snímek z clusteru 29. 11.)."""

import pytest

from conftest import FIRST_FAIL, by_check
from scrape_check import runner
from scrape_check.checks import CHECKS, MSG_NO_MONITOR, MSG_SELECTOR_MISMATCH


@pytest.mark.parametrize("scn,expected", sorted(FIRST_FAIL.items()))
def test_first_fail_matches_spec_30(run_scn, scn, expected):
    assert runner.first_fail(run_scn(scn)) == expected


@pytest.mark.parametrize("scn", sorted(FIRST_FAIL))
def test_run_shape_spec_01(run_scn, scn):
    r = run_scn(scn)
    assert r["module"] == "scrape-check"
    assert [f["check"] for f in r["findings"]] == CHECKS
    assert sum(r["summary"].values()) == 8
    for f in r["findings"]:
        assert f["status"] in ("pass", "warn", "fail", "error", "skip")
        assert f["confidence"] in ("high", "medium", "low")
        assert f["target"] == {"kind": "Service", "namespace": f"scn-{scn[1:]}", "name": "podinfo"}
        assert f["message"]
        for e in f["evidence"]:
            assert e["source"] in ("k8s", "prometheus")
            assert len(e["result"]) <= 2000


def test_s00_everything_passes(run_scn):
    r = run_scn("S00")
    assert r["summary"]["pass"] == 8, [(f["check"], f["status"], f["message"]) for f in r["findings"]]


def test_s01_vs_s02_messages_differ(run_scn):
    s01 = by_check(run_scn("S01"))["scrape_config_present"]["message"]
    s02 = by_check(run_scn("S02"))["scrape_config_present"]["message"]
    assert MSG_NO_MONITOR in s01 and MSG_SELECTOR_MISMATCH not in s01
    assert MSG_SELECTOR_MISMATCH in s02
    # SC3 evidence lists all monitors in the namespace and their selectors
    ev = by_check(run_scn("S02"))["scrape_config_present"]["evidence"]
    assert any("app=pod-info" in e["result"] for e in ev)


def test_s01_skips_monitor_dependent_checks(run_scn):
    f = by_check(run_scn("S01"))
    assert f["scrape_port_match"]["status"] == "skip"
    assert f["selected_by_prometheus"]["status"] == "skip"
    assert f["target_active"]["status"] == "fail"
    assert f["target_healthy"]["status"] == "skip"
    assert f["series_present"]["status"] == "skip"


def test_s03_port_evidence(run_scn):
    f = by_check(run_scn("S03"))["scrape_port_match"]
    assert "metrics" in f["message"] and "http" in f["message"]


def test_s04_selector_evidence(run_scn):
    f = by_check(run_scn("S04"))["selected_by_prometheus"]
    assert "release=kps" in " ".join(e["result"] for e in f["evidence"])


@pytest.mark.parametrize("scn,needle", [
    ("S05", "404"),
    ("S06", "connection refused"),
    ("S07", "context deadline exceeded"),
    ("S08", "context deadline exceeded"),
    ("S09", "context deadline exceeded"),
])
def test_sc7_last_error(run_scn, scn, needle):
    f = by_check(run_scn(scn))["target_healthy"]
    assert f["status"] == "fail"
    assert needle in f["message"]
    ev = " ".join(e["result"] for e in f["evidence"])
    assert "lastError=" in ev and "lastScrape=" in ev and needle in ev


def test_s07_s08_s09_look_the_same(run_scn):
    """Spec 30: porovnávač je nerozliší (argument pro agenta)."""
    def shape(scn):
        return [(f["check"], f["status"]) for f in run_scn(scn)["findings"]]
    assert shape("S07") == shape("S08") == shape("S09")


def test_s10_selector_matches_no_pod(run_scn):
    f = by_check(run_scn("S10"))["endpoints_ready"]
    assert f["status"] == "fail" and "podinfo-v2" in f["message"]


def test_sc8_uses_scraped_samples_only(run_scn):
    """Spec 30 SC8 (upraveno): ne široký selektor, který najde i série kube-state-metrics."""
    f = by_check(run_scn("S00"))["series_present"]
    assert f["status"] == "pass"
    assert "scrape_samples_scraped" in f["evidence"][0]["query"]
    assert by_check(run_scn("S07"))["series_present"]["status"] == "fail"


def test_service_not_found(run_scn):
    r = run_scn("S00", service="nope")
    f = by_check(r)
    assert f["service_exists"]["status"] == "fail"
    assert all(f[c]["status"] == "skip" for c in CHECKS[1:])


def test_invalid_names_rejected(cfg, kube, prom):
    with pytest.raises(ValueError):
        runner.run(cfg, kube, prom, "scn-00", 'x"}or{')
    with pytest.raises(ValueError):
        runner.run(cfg, kube, prom, "", "podinfo")


def test_api_errors_become_error_findings(cfg, kube):
    class DeadProm:
        def targets(self):
            raise ConnectionError("prometheus down")

        def query(self, q):
            raise ConnectionError("prometheus down")

    f = by_check(runner.run(cfg, kube, DeadProm(), "scn-00", "podinfo"))
    assert f["target_active"]["status"] == "error"
    assert f["target_active"]["confidence"] == "low"
    assert f["target_healthy"]["status"] == "skip"
    assert f["selected_by_prometheus"]["status"] == "pass"  # kube part still works


def test_missing_prometheus_cr_is_error(kube, prom):
    from scrape_check.config import Config

    cfg = Config(prometheus_cr="monitoring/does-not-exist")
    f = by_check(runner.run(cfg, kube, prom, "scn-00", "podinfo"))
    assert f["selected_by_prometheus"]["status"] == "error"
