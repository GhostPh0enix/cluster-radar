import json
import threading
import time
import urllib.error
import urllib.request
import uuid

import pytest
from conftest import FakeKube, cfg_for, free_port, ingress, tls_secret

from cert_check import cli, metrics, runner
from cert_check.api import Service, create_app

H1, H2 = "a.example.test", "b.example.test"


@pytest.fixture
def cluster(pki, tls_server):
    """Two hosts behind one local server; b has 20 days left (warn)."""
    c1, k1 = pki.cert([H1, H2], days=90)
    c2, _ = pki.cert([H2], days=20)
    srv = tls_server(c1, k1)
    kube = FakeKube(
        ingresses=[ingress("web", "app", [{"hosts": [H1], "secretName": "a-tls"},
                                          {"hosts": [H2], "secretName": "b-tls"}])],
        secrets={("web", "a-tls"): tls_secret(c1), ("web", "b-tls"): tls_secret(c2)},
    )
    return kube, cfg_for(srv, resolve={H1: "127.0.0.1", H2: "127.0.0.1"})


def test_run_contract(cluster):
    kube, cfg = cluster
    run = runner.run(cfg, kube).run
    uuid.UUID(run["run_id"], version=4)
    assert run["module"] == "cert-check"
    assert run["started_at"].endswith("Z") and run["finished_at"] >= run["started_at"]
    assert len(run["findings"]) == 12
    assert [t["status"] for t in run["targets"]] == ["pass", "fail"]
    assert run["targets"][1]["checks"]["tls_match"] == "fail" and run["targets"][1]["message"].startswith("3/5")
    assert run["summary"] == {"pass": 8, "warn": 1, "fail": 1, "error": 0, "skip": 2}  # b: CC2 warn, CC4 fail; CC6 skip (bez Prometheu)
    for f in run["findings"]:
        assert set(f) == {"module", "check", "status", "confidence", "target", "message", "evidence"}
        assert set(f["target"]) == {"kind", "namespace", "name", "host"}
        assert f["confidence"] in ("high", "medium", "low")
        for e in f["evidence"]:
            assert e["source"] in ("k8s", "prometheus", "hubble", "tls", "http", "dns", "kyverno")
            assert len(e["result"]) <= 2000
    assert [f["target"]["host"] for f in run["findings"]] == [H1] * 6 + [H2] * 6


def test_empty_cluster():
    run = runner.run(cfg_for(), FakeKube()).run
    assert run["findings"] == [] and sum(run["summary"].values()) == 0


def test_discovery_error_fails_the_run():
    with pytest.raises(RuntimeError):
        runner.run(cfg_for(), FakeKube(fail={"ingresses": RuntimeError("HTTP 403")}))


def test_metrics_render(cluster):
    kube, cfg = cluster
    rr = runner.run(cfg, kube)
    txt = metrics.render(rr, 1700000000.0, 1.5)
    assert f'clusterradar_cert_not_after_timestamp_seconds{{namespace="web",secret="a-tls",host="{H1}"}}' in txt
    assert f'clusterradar_cert_check_status{{host="{H2}",check="secret_validity"}} 1' in txt
    assert f'clusterradar_cert_check_status{{host="{H2}",check="tls_match"}} 2' in txt
    assert "clusterradar_cert_check_last_run_timestamp_seconds 1700000000" in txt
    # every sample line is unique (duplicate series break the whole scrape)
    samples = [ln.rsplit(" ", 1)[0] for ln in txt.splitlines() if ln and not ln.startswith("#")]
    assert len(samples) == len(set(samples))


def test_metrics_same_host_two_secrets_keeps_worst(pki, tls_server):
    c1, k1 = pki.cert([H1])
    srv = tls_server(c1, k1)
    kube = FakeKube(ingresses=[ingress("web", "x", [{"hosts": [H1], "secretName": "good"}]),
                               ingress("web", "y", [{"hosts": [H1], "secretName": "missing"}])],
                    secrets={("web", "good"): tls_secret(c1)})
    txt = metrics.render(runner.run(cfg_for(srv, resolve={H1: "127.0.0.1"}), kube))
    assert txt.count(f'clusterradar_cert_check_status{{host="{H1}",check="secret_present"}}') == 1
    assert f'clusterradar_cert_check_status{{host="{H1}",check="secret_present"}} 2' in txt


def test_metrics_escaping_and_empty():
    assert metrics._labels(host='a"b\\c\n') == '{host="a\\"b\\\\c\\n"}'
    assert "clusterradar_cert_check_last_run_timestamp_seconds 0" in metrics.render(None)


# --- HTTP API (real uvicorn on a free port) ------------------------------------------------------

@pytest.fixture
def api(cluster):
    import uvicorn

    kube, cfg = cluster
    svc = Service(cfg, kube)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(svc, scheduler=False), host="127.0.0.1", port=port,
                                           log_config=None, access_log=False))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", svc
    server.should_exit = True
    th.join(5)


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, method=method, data=body)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers.get("content-type"), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("content-type"), e.read().decode()


def test_api_healthz_run_metrics(api):
    base, svc = api
    assert call(base + "/healthz")[0] == 200
    code, _, txt = call(base + "/metrics")
    assert code == 200 and "last_run_timestamp_seconds 0" in txt  # no run yet

    code, ctype, body = call(base + "/api/v1/run", "POST", b'{"namespace": null}')
    assert code == 200 and ctype.startswith("application/json")
    assert len(json.loads(body)["findings"]) == 12

    code, ctype, txt = call(base + "/metrics")
    assert ctype.startswith("text/plain") and f'host="{H1}"' in txt

    # namespace run does not replace the metrics snapshot
    last = svc.last
    code, _, body = call(base + "/api/v1/run", "POST", b'{"namespace": "nothing-here"}')
    assert code == 200 and json.loads(body)["findings"] == []
    assert svc.last is last

    assert call(base + "/api/v1/run", "POST", b"")[0] == 200  # empty body = all namespaces


@pytest.mark.parametrize("body", [b"not json", b"[1]", b'{"namespace": 5}', b'{"namespace": "Bad_NS"}'])
def test_api_bad_input(api, body):
    base, _ = api
    assert call(base + "/api/v1/run", "POST", body)[0] == 400


def test_api_run_error_is_500(api):
    base, svc = api
    svc.kube.fail = {"ingresses": RuntimeError("HTTP 403 Forbidden")}
    code, _, body = call(base + "/api/v1/run", "POST", b"{}")
    assert code == 500 and "403" in json.loads(body)["error"]


def test_scheduler_runs_at_start(cluster):
    from dataclasses import replace

    kube, cfg = cluster
    svc = Service(replace(cfg, interval_s=3600), kube)
    svc.start_scheduler()
    for _ in range(100):
        if svc.last is not None:
            break
        time.sleep(0.05)
    svc.stop()
    assert svc.last is not None and svc.last_ts


# --- CLI ----------------------------------------------------------------------------------------

def test_cli_run(cluster, monkeypatch, capsys):
    kube, cfg = cluster
    monkeypatch.setattr("cert_check.config.Config.from_env", classmethod(lambda c, env=None: cfg))
    assert cli.main(["run", "--compact"], kube=kube) == 0
    out = capsys.readouterr()
    lines = out.out.strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["module"] == "cert-check"
    assert '"run finished"' in out.err  # logs go to stderr, stdout stays pure JSON


def test_cli_failure_exit_2(monkeypatch, capsys):
    monkeypatch.setattr("cert_check.config.Config.from_env", classmethod(lambda c, env=None: cfg_for()))
    assert cli.main(["run"], kube=FakeKube(fail={"ingresses": RuntimeError("boom")})) == 2
    assert capsys.readouterr().out == ""
