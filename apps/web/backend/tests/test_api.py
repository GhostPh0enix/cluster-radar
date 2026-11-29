import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from radar_web.clients import add_targets, parse_diagnosis
from radar_web.config import Settings
from radar_web.main import create_app

AUTH = ("admin", "heslo")


@pytest.fixture()
def client(tmp_path: Path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>radar</html>", encoding="utf-8")
    settings = replace(
        Settings.from_env(),
        db_path=tmp_path / "radar.db",
        static_dir=static,
        username=AUTH[0],
        password=AUTH[1],
        demo=True,
    )
    with TestClient(create_app(settings)) as c:
        yield c


def wait_done(client, url):
    for _ in range(50):
        body = client.get(url, auth=AUTH).json()
        if body["status"] != "running":
            return body
        time.sleep(0.1)
    raise AssertionError("úloha neskončila")


def test_healthz_without_auth(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_auth_required(client):
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/overview", auth=("admin", "spatne")).status_code == 401
    assert client.get("/").status_code == 401


def test_frontend_served(client):
    assert "radar" in client.get("/", auth=AUTH).text
    assert "radar" in client.get("/moduly/certifikaty", auth=AUTH).text
    assert client.get("/api/neexistuje", auth=AUTH).status_code == 404


def test_cert_check_run(client):
    run_id = client.post("/api/runs/cert-check", auth=AUTH).json()["run_id"]
    run = wait_done(client, f"/api/runs/{run_id}")
    assert run["status"] == "done"
    assert run["result"]["targets"]
    assert any(r["id"] == run_id for r in client.get("/api/runs?module=cert-check", auth=AUTH).json())


def test_investigation(client):
    inv_id = client.post(
        "/api/investigations", json={"question": "Ze služby podinfo v scn-07 nechodí metriky."}, auth=AUTH
    ).json()["id"]
    inv = wait_done(client, f"/api/investigations/{inv_id}")
    assert inv["diagnosis"]["root_cause"] == "network_policy_drop"


def test_overview_and_settings(client):
    ov = client.get("/api/overview", auth=AUTH).json()
    assert ov["cert_check"]["targets_total"] == 4
    assert ov["activity"]
    s = client.put("/api/settings", json={"agent_model": "claude-sonnet-5-5"}, auth=AUTH).json()
    assert s["values"]["agent_model"] == "claude-sonnet-5-5"
    assert client.put("/api/settings", json={"agent_model": "gpt"}, auth=AUTH).status_code == 422


def test_add_targets_worst_status():
    run = add_targets(
        {
            "findings": [
                {"check": "a", "status": "pass", "target": {"host": "x"}},
                {"check": "b", "status": "fail", "target": {"host": "x"}},
                {"check": "c", "status": "skip", "target": {"host": "x"}},
            ]
        }
    )
    assert run["targets"][0]["status"] == "fail"
    assert run["targets"][0]["message"] == "1/3 prošlo. Pozor: b."


def test_parse_diagnosis_last_block():
    text = 'a ```json\n{"root_cause": "x"}\n``` b ```json\n{"root_cause": "y"}\n```'
    assert parse_diagnosis(text)["root_cause"] == "y"
    assert parse_diagnosis("bez bloku") is None


def test_measurement_flow(client):
    cfg = client.get("/api/measurements/config", auth=AUTH).json()
    assert cfg["sets"]["dev"] == ["S00", "S01", "S02", "S05", "S07", "S09", "S10"]
    started = client.post("/api/measurements", json={"scenario_set": "test", "runs": 1}, auth=AUTH)
    assert started.status_code == 202
    m_id = started.json()["id"]
    assert client.post("/api/measurements", json={"scenario_set": "dev"}, auth=AUTH).status_code in (202, 409)
    for _ in range(100):
        m = client.get(f"/api/measurements/{m_id}", auth=AUTH).json()
        if m["status"] not in ("running", "cancelling"):
            break
        time.sleep(0.1)
    assert m["status"] == "done"
    assert m["done"] == 4 and len(m["rows"]) == 4
    assert m["summary"]["evaluated"] == 4
    csv_text = client.get(f"/api/measurements/{m_id}/csv", auth=AUTH).text
    assert csv_text.splitlines()[0].startswith("scenario,run,model,expected,root_cause,correct")
    assert len(csv_text.splitlines()) == 5
    # běhy měření se nepletou do historie dotazů ani přehledu
    assert all("scn-03" not in i["question"] for i in client.get("/api/investigations", auth=AUTH).json())


def test_cost():
    from radar_web.measurement import cost
    assert cost("claude-sonnet-5-5", 1_000_000, 100_000) == 3.0
    assert cost("neznamy", 1, 1) is None


def test_parse_services():
    from radar_web.scrape import parse_services
    text = "namespace,service\nscn-07/podinfo\nscn-10, podinfo\n# komentar\nscn-07 podinfo\nBAD!/x\n"
    assert parse_services(text) == [
        {"namespace": "scn-07", "service": "podinfo"},
        {"namespace": "scn-10", "service": "podinfo"},
    ]


def test_scrape_check_run(client):
    r = client.post("/api/runs/scrape-check", json={"services": "scn-00/podinfo\nscn-10/podinfo\nshop/api"}, auth=AUTH)
    assert r.status_code == 202
    run = wait_done(client, f"/api/runs/{r.json()['run_id']}")
    by = {f"{s['namespace']}/{s['service']}": s for s in run["result"]["services"]}
    assert by["scn-00/podinfo"]["status"] == "pass"
    assert by["scn-10/podinfo"]["first_problem"] == "endpoints_ready"
    assert by["scn-10/podinfo"]["checks"]["series_present"] == "skip"
    assert by["shop/api"]["first_problem"] == "service_exists"
    assert run["summary"] == {"pass": 1, "warn": 0, "fail": 2, "error": 0, "skip": 0}
    assert client.post("/api/runs/scrape-check", json={"services": "jenjedno\n# x"}, auth=AUTH).status_code == 422


def test_chaos_demo_run(client):
    assert [s["id"] for s in client.get("/api/chaos/scenarios", auth=AUTH).json()] == ["K1", "K2", "K3", "K4"]
    r = client.post("/api/chaos/runs", json={"scenario": "K4"}, auth=AUTH)
    assert r.status_code == 202
    assert client.post("/api/chaos/runs", json={"scenario": "K1"}, auth=AUTH).status_code == 409
    live = client.get(f"/api/chaos/runs/{r.json()['id']}", auth=AUTH).json()
    assert live["status"] == "running" and "live" in live
    for _ in range(60):
        run = client.get(f"/api/chaos/runs/{r.json()['id']}", auth=AUTH).json()
        if run["status"] != "running":
            break
        time.sleep(0.2)
    assert run["status"] == "done"
    assert run["result"]["result"] == "fail" and run["result"]["matches_expectation"] is True
    listed = client.get("/api/chaos/runs", auth=AUTH).json()
    assert listed[0]["scenario"] == "K4"
