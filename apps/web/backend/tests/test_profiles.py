"""Spec 52: profily dat (ukázková / čistá), sledované služby a přidání do sledovaných z chatu."""

import sqlite3
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from radar_web.config import Settings
from radar_web.demo import CHAOS_PROPOSALS
from radar_web.main import create_app

AUTH = ("admin", "heslo")


@pytest.fixture(autouse=True)
def fast_demo(monkeypatch):
    from radar_web import demo
    monkeypatch.setattr(demo, "STEP_DELAY_S", 0.01)


def make_settings(tmp_path: Path, demo: bool = True) -> Settings:
    static = tmp_path / "static"
    static.mkdir(exist_ok=True)
    (static / "index.html").write_text("<html>radar</html>", encoding="utf-8")
    return replace(Settings.from_env(), db_path=tmp_path / "radar.db", static_dir=static,
                   username=AUTH[0], password=AUTH[1], demo=demo)


@pytest.fixture()
def client(tmp_path: Path):
    with TestClient(create_app(make_settings(tmp_path))) as c:
        yield c


def get(c, url):
    r = c.get(url, auth=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def wait(c, url):
    for _ in range(100):
        body = get(c, url)
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("úloha neskončila")


def switch(c, name):
    r = c.put("/api/profile", json={"name": name}, auth=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def ask(c, message, page="agent", context=None, agent="radar"):
    r = c.post("/api/chat", json={"page": page, "message": message, "context": context, "agent": agent}, auth=AUTH)
    assert r.status_code == 202, r.text
    return wait(c, f"/api/chat/{r.json()['id']}")


def assert_empty(c):
    ov = get(c, "/api/overview")
    assert ov["cert_check"]["last_run"] is None and ov["activity"] == [] and ov["investigations"]["last"] is None
    assert get(c, "/api/runs") == []
    assert get(c, "/api/chat") == []
    assert get(c, "/api/measurements") == []
    assert get(c, "/api/cert/hosts")["watched"] == []
    assert get(c, "/api/metrics/services")["services"] == []
    assert not any(s["saved"] for s in get(c, "/api/chaos/scenarios"))


# --------------------------------------------------------------------------- profily


def test_profile_switch_and_isolation(client, tmp_path):
    body = get(client, "/api/profile")
    assert body["active"] == "ukazka"
    assert [p["name"] for p in body["profiles"]][:2] == ["ukazka", "cista"]
    assert body["profiles"][1]["label"] == "Čistá"
    assert get(client, "/api/overview")["cert_check"]["targets_total"] == 8  # ukázková data
    client.post("/api/cert/hosts", json={"hosts": ["shop.gphoenix.eu"]}, auth=AUTH)

    assert switch(client, "cista")["active"] == "cista"
    assert (tmp_path / "radar-cista.db").exists()
    assert (tmp_path / "active-profile").read_text(encoding="utf-8").strip() == "cista"
    assert_empty(client)
    assert get(client, "/api/settings")["values"]["cert_check_interval_h"] == 1  # výchozí
    client.put("/api/settings", json={"cert_check_interval_h": 0}, auth=AUTH)
    client.post("/api/cert/hosts", json={"hosts": ["example.org"]}, auth=AUTH)
    saved = client.post("/api/chaos/scenarios", json={"scenario": CHAOS_PROPOSALS["storefront"]}, auth=AUTH)
    assert saved.status_code == 201

    switch(client, "ukazka")
    assert [w["host"] for w in get(client, "/api/cert/hosts")["watched"]] == ["shop.gphoenix.eu"]
    assert get(client, "/api/settings")["values"]["cert_check_interval_h"] == 1
    assert not any(s["saved"] for s in get(client, "/api/chaos/scenarios"))
    assert len(get(client, "/api/metrics/services")["services"]) == 13  # demo seed sleduje služby demo prostředí

    switch(client, "cista")
    assert [w["host"] for w in get(client, "/api/cert/hosts")["watched"]] == ["example.org"]
    assert get(client, "/api/settings")["values"]["cert_check_interval_h"] == 0
    # stejné jméno = nic se neděje, neplatné jméno = 422
    assert switch(client, "cista")["active"] == "cista"
    assert client.put("/api/profile", json={"name": "Špatné jméno"}, auth=AUTH).status_code == 422


def test_profile_persisted_and_clean_not_seeded_in_demo(tmp_path):
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings)) as c:
        switch(c, "cista")
    # restart v demo režimu: aktivní zůstane čistá a nic se do ní nenaplní
    with TestClient(create_app(settings)) as c:
        assert get(c, "/api/profile")["active"] == "cista"
        assert_empty(c)
        # nový profil se založí prázdný
        assert switch(c, "druhy")["active"] == "druhy"
        assert_empty(c)
        assert "druhy" in [p["name"] for p in get(c, "/api/profile")["profiles"]]
        # ukázková se v demo režimu po přepnutí zpět naplní, jen když je prázdná
        switch(c, "ukazka")
        assert get(c, "/api/overview")["cert_check"]["targets_total"] == 8


def test_profile_reset(client, tmp_path):
    switch(client, "cista")
    client.post("/api/cert/hosts", json={"hosts": ["example.org"]}, auth=AUTH)
    # aktivní profil jen s potvrzením
    assert client.post("/api/profile/reset", json={"name": "cista"}, auth=AUTH).status_code == 409
    r = client.post("/api/profile/reset", json={"name": "cista", "confirm": True}, auth=AUTH)
    assert r.status_code == 200 and r.json()["active"] == "cista"
    assert_empty(client)

    client.post("/api/cert/hosts", json={"hosts": ["example.org"]}, auth=AUTH)
    switch(client, "ukazka")
    # neaktivní profil se smaže bez potvrzení
    assert client.post("/api/profile/reset", json={"name": "cista"}, auth=AUTH).status_code == 200
    assert not (tmp_path / "radar-cista.db").exists()
    switch(client, "cista")
    assert_empty(client)

    # ukázková v demo režimu = znovu naplnit
    switch(client, "ukazka")
    client.post("/api/cert/hosts", json={"hosts": ["example.org"]}, auth=AUTH)
    client.post("/api/profile/reset", json={"name": "ukazka", "confirm": True}, auth=AUTH)
    assert get(client, "/api/cert/hosts")["watched"] == []
    assert get(client, "/api/overview")["cert_check"]["targets_total"] == 8


def test_profile_reset_real_data_refused(tmp_path):
    with TestClient(create_app(make_settings(tmp_path, demo=False))) as c:
        assert c.post("/api/profile/reset", json={"name": "ukazka", "confirm": True}, auth=AUTH).status_code == 400
        assert c.post("/api/profile/reset", json={"name": "cista"}, auth=AUTH).status_code == 200


def test_profile_switch_refused_while_running(client):
    db = client.app.state.db
    for start, finish in [
        (lambda: db.create_investigation("i1", "otázka", None), lambda: db.finish_investigation("i1", answer="a")),
        (lambda: db.create_run("r1", "cert-check"), lambda: db.finish_run("r1", {"summary": {}})),
        (lambda: db.create_measurement("m1", "dev", ["S00"], 1, None), lambda: db.set_measurement_status("m1", "done")),
    ]:
        start()
        assert client.put("/api/profile", json={"name": "cista"}, auth=AUTH).status_code == 409
        assert client.post("/api/profile/reset", json={"name": "ukazka", "confirm": True},
                           auth=AUTH).status_code == 409
        finish()
    assert switch(client, "cista")["active"] == "cista"


def test_stale_running_aborted_on_restart(tmp_path):
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings)) as c:
        c.app.state.db.create_investigation("i1", "otázka", None)
    with TestClient(create_app(settings)) as c:
        inv = get(c, "/api/investigations/i1")
        assert inv["status"] == "error" and inv["error"]
        assert switch(c, "cista")["active"] == "cista"


# --------------------------------------------------------------------------- sledované služby


def test_watched_services_flow(client):
    switch(client, "cista")
    assert client.post("/api/runs/scrape-check", json={}, auth=AUTH).status_code == 409
    assert client.post("/api/runs/scrape-check", auth=AUTH).status_code == 409
    r = client.post("/api/metrics/services", json={"services": ["Shop/Storefront", "checkout/checkout"]}, auth=AUTH)
    assert r.status_code == 200 and r.json()["added"] == 2
    assert client.post("/api/metrics/services", json={"services": ["shop/storefront"]}, auth=AUTH).json()["added"] == 0
    assert client.post("/api/metrics/services", json={"services": ["jenjedno"]}, auth=AUTH).status_code == 422
    assert client.post("/api/metrics/services", json={"services": ["a/b"], "source": "x"}, auth=AUTH).status_code == 422
    services = get(client, "/api/metrics/services")["services"]
    assert [(s["namespace"], s["service"], s["source"]) for s in services] == [
        ("checkout", "checkout", "manual"), ("shop", "storefront", "manual")]

    run_id = client.post("/api/runs/scrape-check", auth=AUTH).json()["run_id"]
    run = wait(client, f"/api/runs/{run_id}")
    assert {f"{s['namespace']}/{s['service']}" for s in run["result"]["services"]} == {
        "checkout/checkout", "shop/storefront"}
    # jednorázový seznam funguje dál (měřicí sada)
    once = client.post("/api/runs/scrape-check", json={"services": "scn-00/podinfo"}, auth=AUTH).json()
    assert once["services"] == 1

    assert [s["service"] for s in client.delete("/api/metrics/services/shop/storefront", auth=AUTH).json()["services"]] == [
        "checkout"]
    assert client.delete("/api/metrics/services/shop/storefront", auth=AUTH).status_code == 404


def test_watched_services_migrated_from_last_run(tmp_path):
    """Starší DB bez tabulky watched_services: služby se převezmou z poslední kontroly sběru metrik."""
    from radar_web.db import Database
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, module TEXT NOT NULL, status TEXT NOT NULL, "
                "trigger TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, summary TEXT, result TEXT, error TEXT)")
    con.execute("INSERT INTO runs VALUES ('r', 'scrape-check', 'done', 'manual', '2026-12-01T00:00:00Z', NULL, NULL, "
                "'{\"services\": [{\"namespace\": \"shop\", \"service\": \"cart\"}]}', NULL)")
    con.commit()
    con.close()
    db = Database(path)
    assert [(s["namespace"], s["service"]) for s in db.list_watched_services()] == [("shop", "cart")]
    db.close()


# --------------------------------------------------------------------------- přidání do sledovaných z chatu


@pytest.mark.parametrize("question,expected", [
    ("Proč checkout nedává metriky?", ("service", "checkout/checkout")),
    ("Proč payments nedává metriky?", ("service", "payments/payments")),
    ("Proč pay.gphoenix.eu hází SSL chybu?", ("host", "pay.gphoenix.eu")),
    ("Za jak dlouho vyprší status.gphoenix.eu?", ("host", "status.gphoenix.eu")),
    ("Proč logs.gphoenix.eu hlásí chybu certifikátu?", ("host", "logs.gphoenix.eu")),
    ("Co znamená ResolvedRefs=False u listeneru?", None),
    ("Proč reviews nedává metriky?", ("service", "shop/reviews")),
])
def test_chat_auto_add_demo(client, question, expected):
    switch(client, "cista")
    msg = ask(client, question)
    assert msg["status"] == "done"
    if expected is None:
        assert msg["auto_added"] == []
        assert get(client, "/api/cert/hosts")["watched"] == []
        assert get(client, "/api/metrics/services")["services"] == []
        return
    kind, name = expected
    (item,) = msg["auto_added"]
    assert item["kind"] == kind and item["watched"] is True and item["run_id"]
    run = wait(client, f"/api/runs/{item['run_id']}")
    assert run["status"] == "done"
    if kind == "host":
        assert item["host"] == name
        watched = get(client, "/api/cert/hosts")["watched"]
        assert [(w["host"], w["source"]) for w in watched] == [(name, "chat")]
        assert name in {t["target"]["host"] for t in run["result"]["targets"]}  # řádek má hned stav
        undo = f"/api/cert/hosts/{name}"
    else:
        assert f"{item['namespace']}/{item['service']}" == name
        services = get(client, "/api/metrics/services")["services"]
        assert [(f"{s['namespace']}/{s['service']}", s["source"]) for s in services] == [(name, "chat")]
        assert name in {f"{s['namespace']}/{s['service']}" for s in run["result"]["services"]}
        undo = f"/api/metrics/services/{name}"
    # znovu stejný dotaz: už se sleduje, nic se nepřidá
    assert ask(client, question)["auto_added"] == []
    # „Vrátit“ = DELETE, zpráva pak ukáže watched: false
    assert client.delete(undo, auth=AUTH).status_code == 200
    assert get(client, f"/api/chat/{msg['id']}")["auto_added"][0]["watched"] is False
    thread = get(client, f"/api/chat?thread_id={msg['thread_id']}")
    assert thread[0]["auto_added"][0]["watched"] is False


def test_chat_auto_add_from_page_context(client):
    switch(client, "cista")
    ctx = {"selected": {"host": "pay.gphoenix.eu", "status": "fail"}}
    msg = ask(client, "Proč to nefunguje?", page="certifikaty", context=ctx)
    assert msg["auto_added"][0]["host"] == "pay.gphoenix.eu"


def test_chat_auto_add_only_radar(client):
    switch(client, "cista")
    msg = ask(client, "Ze služby checkout v namespace checkout nechodí metriky. Proč?", agent="scrape-investigator")
    assert msg["auto_added"] == []
    assert get(client, "/api/metrics/services")["services"] == []


def test_chat_auto_add_real_mode(tmp_path, monkeypatch):
    """Mimo demo: subject z diagnózy agenta radar, kontrola hostu jde přes cert-check."""
    from radar_web import clients

    class Resp:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    text = ('Odpověď.\n```json\n{"topic": "certificates", "subject": {"host": "Pay.Example.cz"}, '
            '"root_cause": "san_mismatch", "confidence": "high", "steps": []}\n```')
    monkeypatch.setattr(clients.httpx, "post", lambda url, json, timeout: Resp({"result": {
        "contextId": "c", "status": {"state": "completed"}, "artifacts": [{"parts": [{"kind": "text", "text": text}]}]}}))
    monkeypatch.setattr(clients, "detect_model", lambda s: None)
    monkeypatch.setattr(clients, "run_cert_check", lambda settings, hosts=None: {"findings": []})
    monkeypatch.setattr(clients, "cert_check_host", lambda settings, host, port=443: {"findings": [
        {"check": "dns_resolve", "status": "pass", "target": {"kind": "Host", "host": host}}]})
    with TestClient(create_app(make_settings(tmp_path, demo=False))) as c:
        msg = ask(c, "Proč SSL chyba?", page="certifikaty")
        assert msg["auto_added"][0]["host"] == "pay.example.cz"
        run = wait(c, f"/api/runs/{msg['auto_added'][0]['run_id']}")
        assert run["result"]["targets"][0]["target"]["host"] == "pay.example.cz"
