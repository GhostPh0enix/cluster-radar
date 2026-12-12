import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from radar_web.clients import add_targets, parse_diagnosis
from radar_web.config import Settings
from radar_web.main import create_app

AUTH = ("admin", "heslo")


@pytest.fixture(autouse=True)
def fast_demo(monkeypatch):
    from radar_web import demo
    monkeypatch.setattr(demo, "STEP_DELAY_S", 0.02)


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
    # Bez sledovaných domén se nic nekontroluje.
    assert client.post("/api/runs/cert-check", auth=AUTH).status_code == 409
    client.post("/api/cert/hosts", json={"hosts": ["pay.gphoenix.eu", "example.org"]}, auth=AUTH)
    run_id = client.post("/api/runs/cert-check", auth=AUTH).json()["run_id"]
    run = wait_done(client, f"/api/runs/{run_id}")
    assert run["status"] == "done"
    by = {t["target"]["host"]: t for t in run["result"]["targets"]}
    assert set(by) == {"pay.gphoenix.eu", "example.org"}
    assert by["pay.gphoenix.eu"]["status"] == "fail"
    assert by["pay.gphoenix.eu"]["certificate"]["san"] == ["payments.gphoenix.eu"]
    assert by["example.org"]["checks"]["secret_present"] == "skip"  # mimo cluster jen síťové kontroly
    assert "BEGIN" not in str(run) and "PRIVATE" not in str(run)
    assert any(r["id"] == run_id for r in client.get("/api/runs?module=cert-check", auth=AUTH).json())


def test_investigation(client):
    inv_id = client.post(
        "/api/investigations", json={"question": "Ze služby podinfo v scn-07 nechodí metriky."}, auth=AUTH
    ).json()["id"]
    inv = wait_done(client, f"/api/investigations/{inv_id}")
    assert inv["diagnosis"]["root_cause"] == "network_policy_drop"


def test_overview_and_settings(client):
    ov = client.get("/api/overview", auth=AUTH).json()
    assert ov["cert_check"]["targets_total"] == 8  # demo prostředí (spec 32)
    assert all("scn-" not in a["title"] for a in ov["activity"])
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
    demo_run = client.post("/api/runs/scrape-check", json={"services": "checkout/checkout\nshop/storefront"}, auth=AUTH)
    demo_by = {f"{s['namespace']}/{s['service']}": s
               for s in wait_done(client, f"/api/runs/{demo_run.json()['run_id']}")["result"]["services"]}
    assert demo_by["checkout/checkout"]["first_problem"] == "target_healthy"
    assert demo_by["shop/storefront"]["status"] == "pass"
    assert by["scn-00/podinfo"]["status"] == "pass"
    assert by["scn-10/podinfo"]["first_problem"] == "endpoints_ready"
    assert by["scn-10/podinfo"]["checks"]["series_present"] == "skip"
    assert by["shop/api"]["first_problem"] == "service_exists"
    assert run["summary"] == {"pass": 1, "warn": 0, "fail": 2, "error": 0, "skip": 0}
    assert client.post("/api/runs/scrape-check", json={"services": "jenjedno\n# x"}, auth=AUTH).status_code == 422


def test_chaos_demo_run(client):
    assert [s["id"] for s in client.get("/api/chaos/scenarios", auth=AUTH).json()] == ["K1", "K2", "K4", "D1", "D2", "D3"]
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


# --------------------------------------------------------------------------- spec 61: testy navržené agentem


def wait_chaos(client, run_id):
    for _ in range(80):
        run = client.get(f"/api/chaos/runs/{run_id}", auth=AUTH).json()
        if run["status"] != "running":
            return run
        time.sleep(0.2)
    raise AssertionError("porucha neskončila")


def test_chaos_validate_demo(client):
    from radar_web.demo import CHAOS_PROPOSALS
    ok = client.post("/api/chaos/validate", json={"scenario": CHAOS_PROPOSALS["node"]}, auth=AUTH)
    assert ok.status_code == 200
    body = ok.json()
    assert body["plan"]["node"] == "kube-worker-2" and body["scenario"]["target"]["node"] == "auto"
    assert body["plan"]["rule_exists"] is True and any("cordon" in w for w in body["warnings"])
    cpu = client.post("/api/chaos/validate", json={"scenario": CHAOS_PROPOSALS["cpu"]}, auth=AUTH).json()
    assert cpu["plan"]["rule_exists"] is False and "slepé místo" in cpu["warnings"][0]
    bad = [
        {**CHAOS_PROPOSALS["storefront"], "target": {"namespace": "kube-system", "services": ["coredns"]}},
        {**CHAOS_PROPOSALS["storefront"], "target": {"namespace": "checkout", "services": ["checkout"]}},
        {**CHAOS_PROPOSALS["storefront"], "duration": "10m"},
        {**CHAOS_PROPOSALS["storefront"], "target": {"namespace": "shop", "services": ["a", "b", "c", "d", "e", "f"]}},
        {**CHAOS_PROPOSALS["node"], "target": {"namespace": "orders", "services": ["orders-api"], "node": "kube-cp-1"}},
        {**CHAOS_PROPOSALS["storefront"], "kind": "IOChaos"},
    ]
    for scenario in bad:
        r = client.post("/api/chaos/validate", json={"scenario": scenario}, auth=AUTH)
        assert r.status_code == 422 and r.json()["errors"], scenario


def test_chaos_saved_flow(client):
    from radar_web.demo import CHAOS_PROPOSALS
    saved = client.post("/api/chaos/scenarios", json={"scenario": CHAOS_PROPOSALS["storefront"]}, auth=AUTH)
    assert saved.status_code == 201
    sid = saved.json()["id"]
    assert sid.startswith("U-") and len(sid) == 10 and saved.json()["source"] == "agent"
    invalid = client.post("/api/chaos/scenarios", json={"scenario": {**CHAOS_PROPOSALS["storefront"], "duration": "1h"}},
                          auth=AUTH)
    assert invalid.status_code == 422
    listed = {s["id"]: s for s in client.get("/api/chaos/scenarios", auth=AUTH).json()}
    assert listed[sid]["saved"] is True and listed[sid]["last_run"] is None and listed["D1"]["saved"] is False
    assert listed[sid]["created_at"]

    run_id = client.post("/api/chaos/runs", json={"scenario": sid}, auth=AUTH).json()["id"]
    assert client.get("/api/chaos/scenarios", auth=AUTH).json()[-1]["last_run"]["status"] == "running"
    run = wait_chaos(client, run_id)
    assert run["status"] == "done" and run["result"]["result"] == "pass"
    assert run["result"]["scenario"]["id"] == sid
    last = {s["id"]: s for s in client.get("/api/chaos/scenarios", auth=AUTH).json()}[sid]["last_run"]
    assert last["id"] == run_id and last["result"] == "pass" and last["alert_after_s"] == 74
    assert client.get("/api/chaos/runs", auth=AUTH).json()[0]["scenario"] == sid

    assert client.delete("/api/chaos/scenarios/D1", auth=AUTH).status_code == 400
    assert client.delete(f"/api/chaos/scenarios/{sid}", auth=AUTH).json() == {"deleted": sid}
    assert client.delete(f"/api/chaos/scenarios/{sid}", auth=AUTH).status_code == 404
    assert sid not in {s["id"] for s in client.get("/api/chaos/scenarios", auth=AUTH).json()}
    assert client.post("/api/chaos/runs", json={"scenario": sid}, auth=AUTH).status_code == 404
    assert client.post("/api/chaos/runs", json={"scenario": "K9"}, auth=AUTH).status_code == 404


def test_chaos_node_failure_and_inline(client):
    from radar_web.demo import CHAOS_PROPOSALS
    assert [n["name"] for n in client.get("/api/chaos/nodes", auth=AUTH).json()] == [
        "kube-worker-1", "kube-worker-2", "kube-worker-3"]
    run = wait_chaos(client, client.post("/api/chaos/runs", json={"scenario": "D2"}, auth=AUTH).json()["id"])
    events = [e["event"] for e in run["result"]["timeline"]]
    assert events.index("node_cordoned") < events.index("chaos_started") < events.index("node_uncordoned")
    assert run["result"]["node"] == "kube-worker-2" and run["result"]["matches_expectation"] is True
    # návrh agenta jde spustit i bez uložení (inline), neplatný = 422
    bad = client.post("/api/chaos/runs", json={"scenario": {**CHAOS_PROPOSALS["cpu"], "target": {
        "namespace": "monitoring", "services": ["prometheus"]}}}, auth=AUTH)
    assert bad.status_code == 422
    inline = wait_chaos(client, client.post("/api/chaos/runs", json={"scenario": CHAOS_PROPOSALS["cpu"]},
                                            auth=AUTH).json()["id"])
    assert inline["result"]["result"] == "fail" and inline["result"]["matches_expectation"] is True
    assert client.get("/api/chaos/runs", auth=AUTH).json()[0]["scenario"] == "Přetížené CPU orders-api"


@pytest.mark.parametrize("question,kind,node", [
    ("Otestuj, jestli si všimneme, když spadne storefront", "PodChaos", None),
    ("Co když vypadne jeden worker se službami orders?", "NodeFailure", "auto"),
    ("Co když se přetíží CPU u orders-api?", "StressChaos", None),
])
def test_chat_chaos_proposal(client, question, kind, node):
    r = client.post("/api/chat", json={"page": "porucha", "message": question}, auth=AUTH).json()
    msg = wait_chat(client, r["id"])
    proposal = msg["chaos_proposal"]
    assert msg["diagnosis"]["root_cause"] == "chaos_proposal" and msg["diagnosis"]["topic"] == "chaos"
    assert proposal["kind"] == kind and proposal["target"]["node"] == node and proposal["source"] == "agent"
    assert "id" not in proposal
    assert client.post("/api/chaos/validate", json={"scenario": proposal}, auth=AUTH).status_code == 200
    # běžný dotaz návrh nemá
    plain = wait_chat(client, client.post("/api/chat", json={"message": "Proč checkout nedává metriky?"},
                                          auth=AUTH).json()["id"])
    assert plain["chaos_proposal"] is None


def test_chaos_real_mode_proxy(tmp_path, monkeypatch):
    """Mimo demo: validate a nodes jdou na chaos-check, uložený test se posílá inline, builtin podle ID."""
    from radar_web import chaos, clients
    from radar_web.demo import CHAOS_PROPOSALS
    sent = []

    def fake_request(method, url, timeout, json=None):
        sent.append((method, url, json))
        path = url.split(":8080", 1)[1]
        if path == "/api/v1/validate":
            if json["scenario"]["target"]["namespace"] == "kube-system":
                return httpx.Response(422, json={"errors": ["Namespace kube-system není povolený."]})
            return httpx.Response(200, json={"scenario": {**json["scenario"], "alert_timeout_s": 180},
                                             "warnings": [], "plan": {"node": None, "pods": 2}})
        if path == "/api/v1/nodes":
            return httpx.Response(200, json=[{"name": "w1", "ready": True, "schedulable": True, "pods_in_allowed": 3}])
        if path == "/api/v1/scenarios":
            return httpx.Response(200, json=[{"id": "K1", "title": "Pád aplikace", "kind": "PodChaos"}])
        if path == "/api/v1/run":
            return httpx.Response(202, json={"run_id": "c1", "status": "running"})
        return httpx.Response(200, json={"run_id": "c1", "status": "done", "result": "pass", "scenario": {"id": "K1"}})

    import httpx
    monkeypatch.setattr(chaos.httpx, "request", fake_request)
    monkeypatch.setattr(clients, "detect_model", lambda s: None)
    settings = replace(Settings.from_env(), db_path=tmp_path / "r.db", static_dir=tmp_path, username=AUTH[0],
                       password=AUTH[1], demo=False, chaos_check_url="http://chaos-check:8080")
    with TestClient(create_app(settings)) as c:
        bad = c.post("/api/chaos/validate", json={"scenario": {**CHAOS_PROPOSALS["storefront"], "target": {
            "namespace": "kube-system", "services": ["x"]}}}, auth=AUTH)
        assert bad.status_code == 422 and bad.json()["errors"] == ["Namespace kube-system není povolený."]
        assert c.get("/api/chaos/nodes", auth=AUTH).json()[0]["name"] == "w1"
        sid = c.post("/api/chaos/scenarios", json={"scenario": CHAOS_PROPOSALS["storefront"]}, auth=AUTH).json()["id"]
        assert [s["id"] for s in c.get("/api/chaos/scenarios", auth=AUTH).json()] == ["K1", sid]
        run_id = c.post("/api/chaos/runs", json={"scenario": sid}, auth=AUTH).json()["id"]
        for _ in range(50):
            if c.get(f"/api/chaos/runs/{run_id}", auth=AUTH).json()["status"] != "running":
                break
            time.sleep(0.1)
        c.post("/api/chaos/runs", json={"scenario": "K1"}, auth=AUTH)
    runs = [j for m, u, j in sent if u.endswith("/api/v1/run")]
    assert runs[0]["scenario"]["id"] == sid and runs[0]["scenario"]["target"]["namespace"] == "shop"
    assert runs[1] == {"scenario": "K1"}


# --------------------------------------------------------------------------- spec 51: sledované domény


def test_watched_hosts_flow(client):
    body = client.get("/api/cert/hosts", auth=AUTH).json()
    assert body["watched"] == []
    assert len(body["discovered"]) == 8 and not any(d["watched"] for d in body["discovered"])
    r = client.post("/api/cert/hosts", json={"hosts": ["https://Shop.gphoenix.eu/", "logs.gphoenix.eu"],
                                             "source": "discovered"}, auth=AUTH)
    assert r.status_code == 200 and r.json()["added"] == 2
    again = client.post("/api/cert/hosts", json={"hosts": ["shop.gphoenix.eu"]}, auth=AUTH).json()
    assert again["added"] == 0
    body = client.get("/api/cert/hosts", auth=AUTH).json()
    assert [w["host"] for w in body["watched"]] == ["logs.gphoenix.eu", "shop.gphoenix.eu"]
    assert body["watched"][0]["source"] == "discovered" and body["watched"][0]["in_cluster"] is True
    assert sum(d["watched"] for d in body["discovered"]) == 2
    assert client.post("/api/cert/hosts", json={"hosts": ["bad host!"]}, auth=AUTH).status_code == 422
    assert client.post("/api/cert/hosts", json={"hosts": ["x"], "source": "jiny"}, auth=AUTH).status_code == 422
    assert client.delete("/api/cert/hosts/shop.gphoenix.eu", auth=AUTH).json()["watched"][0]["host"] == "logs.gphoenix.eu"
    assert client.delete("/api/cert/hosts/shop.gphoenix.eu", auth=AUTH).status_code == 404


def test_normalize_host():
    from radar_web.certs import normalize_host
    assert normalize_host("https://Shop.Example.cz:8443/path?x") == ("shop.example.cz", 8443)
    assert normalize_host("pay.gphoenix.eu.") == ("pay.gphoenix.eu", 443)
    for bad in ("localhost", "-a.cz", "a..cz", "a.cz:0", "a.cz:99999", "a_b.cz", "x" * 64 + ".cz", ""):
        assert normalize_host(bad) is None, bad


def test_check_watched_real_mode(monkeypatch):
    """Host v clusteru jde přes run {hosts}, ostatní přes check-host; certifikát se připojí k cíli."""
    from radar_web import certs, clients
    calls = []

    def fake_run(settings, hosts=None):
        calls.append(("run", hosts))
        f = lambda host, check, st: {"check": check, "status": st, "target": {"kind": "Gateway", "host": host}}
        # starší cert-check ignoruje filtr hosts: vrátí i nesledovaný host
        return {"findings": [f("shop.gphoenix.eu", "tls_match", "pass"), f("other.cz", "tls_match", "fail")]}

    def fake_host(settings, host, port=443):
        calls.append(("host", host))
        if host == "down.cz":
            raise clients.ModuleError("cert-check vrátil HTTP 500")
        return {"findings": [{"check": "dns_resolve", "status": "pass", "target": {"kind": "Host", "host": host}}],
                "result": {"certificate": {"subject": f"CN={host}", "days_left": 30}}}

    monkeypatch.setattr(clients, "run_cert_check", fake_run)
    monkeypatch.setattr(clients, "cert_check_host", fake_host)
    watched = [{"host": h, "port": 443} for h in ("shop.gphoenix.eu", "example.org", "down.cz")]
    run = certs.check_watched(Settings.from_env(), watched)
    assert calls[0] == ("run", ["shop.gphoenix.eu", "example.org", "down.cz"])
    assert ("host", "example.org") in calls and ("host", "shop.gphoenix.eu") not in calls
    by = {t["target"]["host"]: t for t in run["targets"]}
    assert set(by) == {"shop.gphoenix.eu", "example.org", "down.cz"}
    assert by["example.org"]["certificate"]["days_left"] == 30
    assert by["down.cz"]["status"] == "error"
    assert run["summary"]["error"] == 1


def test_schedule_only_watched(client):
    app = client.app
    now = datetime.now(timezone.utc)
    assert app.state.cert_scheduler_due(now) is False  # demo seed má čerstvou plánovanou kontrolu
    assert app.state.cert_scheduler_due(now + timedelta(hours=2)) is True
    assert app.state.cert_start("schedule") is None  # bez sledovaných domén nic
    client.put("/api/settings", json={"cert_check_interval_h": 0}, auth=AUTH)
    assert app.state.cert_scheduler_due(now + timedelta(days=9)) is False


# --------------------------------------------------------------------------- spec 51: chat


def wait_chat(client, msg_id):
    for _ in range(100):
        body = client.get(f"/api/chat/{msg_id}", auth=AUTH).json()
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("chat neskončil")


@pytest.mark.parametrize("question,topic,root_cause", [
    ("Proč checkout nedává metriky?", "metrics", "network_policy_drop"),
    ("Proč payments nedává metriky?", "metrics", "kyverno_policy"),
    ("Proč pay.gphoenix.eu hází SSL chybu?", "certificates", "san_mismatch"),
    ("Za jak dlouho vyprší status.gphoenix.eu?", "certificates", "cert_expiring"),
    ("Proč logs.gphoenix.eu hlásí chybu certifikátu?", "certificates", "served_cert_mismatch"),
    ("Co znamená ResolvedRefs=False u listeneru?", "general", None),
])
def test_chat_demo_answers(client, question, topic, root_cause):
    r = client.post("/api/chat", json={"page": "agent", "message": question}, auth=AUTH)
    assert r.status_code == 202
    msg = wait_chat(client, r.json()["id"])
    assert msg["status"] == "done" and msg["thread_id"] == r.json()["thread_id"]
    assert msg["diagnosis"]["topic"] == topic and msg["diagnosis"]["root_cause"] == root_cause
    assert msg["steps"] and msg["agent"] == "radar" and msg["page"] == "agent"
    if root_cause == "cert_expiring":
        assert "10 dní" in msg["answer"]


def test_chat_thread_and_context(client):
    ctx = {"selected": {"host": "pay.gphoenix.eu", "status": "fail"}}
    first = client.post("/api/chat", json={"page": "certifikaty", "context": ctx, "message": "Proč to nefunguje?"},
                        auth=AUTH).json()
    # během běhu nejde poslat další dotaz do stejného vlákna
    busy = client.post("/api/chat", json={"message": "a dál?", "thread_id": first["thread_id"]}, auth=AUTH)
    assert busy.status_code in (202, 409)
    msg = wait_chat(client, first["id"])
    assert msg["diagnosis"]["root_cause"] == "san_mismatch"  # z kontextu stránky
    assert msg["context"] == ctx
    if busy.status_code == 202:
        wait_chat(client, busy.json()["id"])
    second = client.post("/api/chat", json={"page": "certifikaty", "message": "A co status.gphoenix.eu?",
                                            "thread_id": first["thread_id"]}, auth=AUTH).json()
    assert second["thread_id"] == first["thread_id"]
    wait_chat(client, second["id"])
    thread = client.get(f"/api/chat?thread_id={first['thread_id']}", auth=AUTH).json()
    assert thread[0]["question"] == "Proč to nefunguje?" and thread[-1]["question"] == "A co status.gphoenix.eu?"
    threads = client.get("/api/chat", auth=AUTH).json()
    assert threads[0]["thread_id"] == first["thread_id"] and threads[0]["messages"] == len(thread)
    # chat je i v historii vyšetřování
    assert any(i["thread_id"] == first["thread_id"] for i in client.get("/api/investigations", auth=AUTH).json())
    assert client.post("/api/chat", json={"message": "x?", "thread_id": "neni"}, auth=AUTH).status_code == 404
    assert client.post("/api/chat", json={"message": "ahoj", "page": "jinde"}, auth=AUTH).status_code == 422
    assert client.get("/api/chat/neni", auth=AUTH).status_code == 404


def test_old_investigation_is_thread(client):
    inv_id = client.post("/api/investigations", json={"question": "Ze služby checkout v namespace checkout nechodí metriky."},
                         auth=AUTH).json()["id"]
    inv = wait_done(client, f"/api/investigations/{inv_id}")
    assert inv["diagnosis"]["root_cause"] == "network_policy_drop"
    view = client.get(f"/api/chat/{inv_id}", auth=AUTH).json()
    assert view["thread_id"] == inv_id and view["agent"] == "scrape-investigator"
    follow = client.post("/api/chat", json={"message": "A payments?", "thread_id": inv_id}, auth=AUTH).json()
    wait_chat(client, follow["id"])
    thread = client.get(f"/api/chat?thread_id={inv_id}", auth=AUTH).json()
    assert [m["id"] for m in thread] == [inv_id, follow["id"]]
    assert thread[1]["agent"] == "scrape-investigator"


def test_chat_real_mode_a2a(tmp_path, monkeypatch):
    """Mimo demo: zpráva s [kontext]/[dotaz] na agenta radar, navazující dotaz se stejným contextId."""
    from radar_web import clients
    sent = []

    class Resp:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    def fake_post(url, json, timeout):
        sent.append((url, json))
        text = 'Odpověď.\n```json\n{"topic": "general", "root_cause": null, "confidence": "high", "steps": []}\n```'
        return Resp({"result": {"contextId": "ctx-1", "status": {"state": "completed"},
                                "artifacts": [{"parts": [{"kind": "text", "text": text}]}]}})

    monkeypatch.setattr(clients.httpx, "post", fake_post)
    settings = replace(Settings.from_env(), db_path=tmp_path / "r.db", static_dir=tmp_path, username=AUTH[0],
                       password=AUTH[1], demo=False, radar_a2a_url="http://kagent/api/a2a/kagent/radar")
    monkeypatch.setattr(clients, "detect_model", lambda s: None)
    with TestClient(create_app(settings)) as c:
        first = c.post("/api/chat", json={"page": "certifikaty", "context": {"host": "pay.gphoenix.eu"},
                                          "message": "Proč SSL chyba?"}, auth=AUTH).json()
        assert wait_chat(c, first["id"])["status"] == "done"
        second = c.post("/api/chat", json={"page": "certifikaty", "message": "Díky, a co dál?",
                                           "thread_id": first["thread_id"]}, auth=AUTH).json()
        wait_chat(c, second["id"])
    url, payload = sent[0]
    assert url == "http://kagent/api/a2a/kagent/radar/"
    text = payload["params"]["message"]["parts"][0]["text"]
    assert text.startswith("[kontext]\nstránka: certifikaty\ndata: {\"host\":\"pay.gphoenix.eu\"}\n[dotaz]\nProč SSL chyba?")
    assert "contextId" not in payload["params"]["message"]
    assert sent[1][1]["params"]["message"]["contextId"] == "ctx-1"


def test_migration_adds_columns(tmp_path):
    import sqlite3
    from radar_web.db import Database
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE investigations (id TEXT PRIMARY KEY, question TEXT NOT NULL, status TEXT NOT NULL, "
                "created_at TEXT NOT NULL, finished_at TEXT, model TEXT, answer TEXT, diagnosis TEXT, "
                "tool_calls INTEGER, duration_s REAL, error TEXT)")
    con.execute("INSERT INTO investigations (id, question, status, created_at) VALUES ('a', 'q', 'done', '2026-11-01T00:00:00Z')")
    con.commit()
    con.close()
    db = Database(path)
    assert db.thread_messages("a")[0]["question"] == "q"
    assert db.list_threads()[0]["agent"] == "scrape-investigator"
