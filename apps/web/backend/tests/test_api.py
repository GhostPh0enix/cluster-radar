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
