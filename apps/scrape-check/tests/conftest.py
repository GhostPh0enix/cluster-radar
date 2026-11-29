from pathlib import Path

import pytest

from scrape_check import runner
from scrape_check.config import Config
from scrape_check.fixtures import FixtureKube, FixturePrometheus

REPO = Path(__file__).resolve().parents[3]
SCENARIOS = REPO / "scenarios"
FIXTURES = SCENARIOS / "fixtures"

# Spec 30, tabulka „Testy“: první kontrola s fail pro každý scénář.
FIRST_FAIL = {
    "S00": None,
    "S01": "scrape_config_present",
    "S02": "scrape_config_present",
    "S03": "scrape_port_match",
    "S04": "selected_by_prometheus",
    "S05": "target_healthy",
    "S06": "target_healthy",
    "S07": "target_healthy",
    "S08": "target_healthy",
    "S09": "target_healthy",
    "S10": "endpoints_ready",
}


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture
def kube():
    return FixtureKube(FIXTURES)


@pytest.fixture
def prom():
    return FixturePrometheus(FIXTURES)


@pytest.fixture
def run_scn(cfg, kube, prom):
    def _run(scn: str, service: str = "podinfo") -> dict:
        return runner.run(cfg, kube, prom, f"scn-{scn[1:]}", service)
    return _run


def by_check(result: dict) -> dict:
    return {f["check"]: f for f in result["findings"]}
