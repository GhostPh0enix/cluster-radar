"""Spec 21: GET /api/v1/targets, POST /api/v1/check-host, run filter `hosts`, result.certificate, MCP tools."""

import asyncio
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from conftest import FakeKube, cfg_for, free_port, ingress, tls_secret
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from fastmcp import Client

from cert_check import certs, checks, runner, tools, validate
from cert_check.api import Service, create_app

H1, H2 = "a.example.test", "b.example.test"
HX = "outside.example.test"  # no Ingress/Gateway in the cluster
CERT_KEYS = {"subject", "issuer", "san", "not_before", "not_after", "days_left", "serial", "sha256",
             "self_signed", "source"}


def assert_no_secrets(obj):
    """Spec 21: never PEM, private key or Secret data in the output."""
    txt = json.dumps(obj, ensure_ascii=False)
    assert "BEGIN" not in txt and "PRIVATE" not in txt and "tls.key" not in txt


def statuses(run, host=None):
    return {f["check"]: f["status"] for f in run["findings"] if host is None or f["target"]["host"] == host}


@pytest.fixture
def cluster(pki, tls_server):
    """a: valid 90 days (server serves it). b: Secret with another cert (20 days). Both on one local server."""
    c1, k1 = pki.cert([H1, H2, HX], days=90)
    c2, _ = pki.cert([H2], days=20)
    srv = tls_server(c1, k1)
    kube = FakeKube(
        ingresses=[ingress("web", "app", [{"hosts": [H1], "secretName": "a-tls"},
                                          {"hosts": [H2], "secretName": "b-tls"}])],
        secrets={("web", "a-tls"): tls_secret(c1), ("web", "b-tls"): tls_secret(c2)},
    )
    cfg = cfg_for(srv, resolve={H1: "127.0.0.1", H2: "127.0.0.1", HX: "127.0.0.1"})
    return kube, cfg, srv, c1


def sha256_hex(pem):
    return x509.load_pem_x509_certificate(pem).fingerprint(hashes.SHA256()).hex().upper()


# --- validation ----------------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("Shop.Example.CZ", "shop.example.cz"), ("shop.example.cz.", "shop.example.cz"), ("localhost", "localhost"),
    ("a-b.c1", "a-b.c1"), ("x" * 63 + ".cz", "x" * 63 + ".cz"),
])
def test_validate_host_ok(value, expected):
    assert validate.host(value) == expected


@pytest.mark.parametrize("value", [
    None, 5, "", ".", "a..b", "-a.cz", "a-.cz", "a_b.cz", "a b.cz", "*.example.cz", "x" * 64 + ".cz",
    ".".join(["a" * 50] * 5) + ".cz",  # 258 chars
    "http://a.cz", "a.cz:443", "1.2.3.4/32",
])
def test_validate_host_bad(value):
    with pytest.raises(ValueError):
        validate.host(value)


def test_validate_wildcard_only_for_hosts_filter():
    assert validate.hosts(["*.Example.cz", "a.cz", "a.cz"]) == ["*.example.cz", "a.cz"]
    assert validate.hosts(None) is None and validate.hosts([]) == []
    for bad in ("a.cz", [5], ["*"], ["*.*.a.cz"], ["a.cz"] * 1001):
        with pytest.raises(ValueError):
            validate.hosts(bad)


@pytest.mark.parametrize("value", [0, 65536, -1, True, "443", 443.0, None])
def test_validate_port_bad(value):
    with pytest.raises(ValueError):
        validate.port(value)


def test_validate_port_ok():
    assert validate.port(1) == 1 and validate.port(65535) == 65535


# --- certificate block ---------------------------------------------------------------------------

def test_public_info(pki):
    crt, _ = pki.cert([H1, "*.example.test"], days=90)
    info = certs.public_info(x509.load_pem_x509_certificate(crt), "secret")
    assert set(info) == CERT_KEYS
    assert info["subject"] == f"CN={H1}" and info["issuer"] == "CN=test-ca"
    assert info["san"] == [H1, "*.example.test"] and info["days_left"] == 90
    assert info["not_after"].endswith("Z") and info["not_before"] < info["not_after"]
    assert info["sha256"] == sha256_hex(crt) and int(info["serial"], 16) > 0
    assert info["self_signed"] is False and info["source"] == "secret"
    assert certs.public_info(pki.ca, "server")["self_signed"] is True
    assert_no_secrets(info)


# --- check-host ----------------------------------------------------------------------------------

def test_check_host_in_cluster(cluster):
    kube, cfg, srv, c1 = cluster
    run = runner.check_host(cfg, kube, H1, srv.port)
    assert run["module"] == "cert-check" and len(run["findings"]) == 6
    assert [t["target"] for t in run["targets"]] == [{"kind": "Ingress", "namespace": "web", "name": "app", "host": H1}]
    assert statuses(run) == {"secret_present": "pass", "secret_validity": "pass", "dns_resolve": "pass",
                             "tls_match": "pass", "http_reachable": "pass", "alert_present": "skip"}
    cert = run["certificate"]
    assert set(cert) == CERT_KEYS and cert["source"] == "server" and cert["sha256"] == sha256_hex(c1)
    assert_no_secrets(run)


def test_check_host_in_cluster_mismatch_shows_server_cert(cluster):
    kube, cfg, srv, c1 = cluster
    run = runner.check_host(cfg, kube, H2, srv.port)
    assert statuses(run)["tls_match"] == "fail" and statuses(run)["secret_validity"] == "warn"
    assert run["certificate"]["source"] == "server" and run["certificate"]["sha256"] == sha256_hex(c1)


def test_check_host_all_targets_with_same_host(pki, tls_server):
    c1, k1 = pki.cert([H1])
    srv = tls_server(c1, k1)
    kube = FakeKube(ingresses=[ingress("web", "x", [{"hosts": [H1], "secretName": "good"}]),
                               ingress("shop", "y", [{"hosts": [H1], "secretName": "missing"}])],
                    secrets={("web", "good"): tls_secret(c1)})
    run = runner.check_host(cfg_for(srv, resolve={H1: "127.0.0.1"}), kube, H1, srv.port)
    assert len(run["targets"]) == 2 and len(run["findings"]) == 12
    assert sorted(t["status"] for t in run["targets"]) == ["fail", "pass"]
    assert run["certificate"]["source"] == "server"


def test_check_host_secret_cert_when_server_unreachable(pki, monkeypatch):
    """DNS fails → no handshake → certificate is the leaf from the Secret (source: secret)."""
    c1, _ = pki.cert([H1])
    kube = FakeKube(ingresses=[ingress("web", "x", [{"hosts": [H1], "secretName": "s"}])],
                    secrets={("web", "s"): tls_secret(c1)})
    monkeypatch.setattr(checks, "_getaddrinfo", lambda h, p: (_ for _ in ()).throw(socket.gaierror("nope")))
    run = runner.check_host(cfg_for(), kube, H1)
    assert statuses(run)["dns_resolve"] == "fail" and statuses(run)["tls_match"] == "skip"
    assert run["certificate"]["source"] == "secret" and run["certificate"]["sha256"] == sha256_hex(c1)
    assert_no_secrets(run)


def test_check_host_wildcard_target(pki, tls_server):
    """Ingress `*.example.test` covers `x.example.test`: checked as the concrete host."""
    c1, k1 = pki.cert(["*.example.test"])
    srv = tls_server(c1, k1)
    host = "x.example.test"
    kube = FakeKube(ingresses=[ingress("web", "w", [{"hosts": ["*.example.test"], "secretName": "w"}])],
                    secrets={("web", "w"): tls_secret(c1)})
    run = runner.check_host(cfg_for(srv, resolve={host: "127.0.0.1"}), kube, host, srv.port)
    assert run["targets"][0]["target"] == {"kind": "Ingress", "namespace": "web", "name": "w", "host": host}
    assert run["targets"][0]["status"] == "pass" and statuses(run)["secret_present"] == "pass"


def test_check_host_outside_cluster(cluster):
    kube, cfg, srv, c1 = cluster
    run = runner.check_host(cfg, kube, HX, srv.port)
    assert run["targets"][0]["target"] == {"kind": "External", "namespace": "", "name": HX, "host": HX}
    assert statuses(run) == {"secret_present": "skip", "secret_validity": "pass", "dns_resolve": "pass",
                             "tls_match": "pass", "http_reachable": "pass", "alert_present": "skip"}
    f = {f["check"]: f for f in run["findings"]}
    assert "není v clusteru" in f["secret_present"]["message"]
    assert f["secret_validity"]["evidence"][0]["source"] == "tls"  # from the server, not from a Secret
    assert run["targets"][0]["message"] == "4/4 prošlo."
    assert run["certificate"]["source"] == "server" and HX in run["certificate"]["san"]
    assert run["certificate"]["days_left"] == 90
    assert_no_secrets(run)


@pytest.mark.parametrize("sans, days, expect", [
    (["other.example.test"], 90, {"tls_match": "fail", "secret_validity": "fail"}),  # host not in SAN
    ([HX], 20, {"tls_match": "pass", "secret_validity": "warn"}),
    ([HX], 5, {"tls_match": "pass", "secret_validity": "fail"}),
    ([HX], -3, {"tls_match": "fail", "secret_validity": "fail"}),  # expired
])
def test_check_host_outside_cluster_bad_cert(pki, tls_server, sans, days, expect):
    crt, key = pki.cert(sans, days=days, start_days_ago=max(1, -days + 30))
    srv = tls_server(crt, key)
    run = runner.check_host(cfg_for(srv, resolve={HX: "127.0.0.1"}), FakeKube(), HX, srv.port)
    st = statuses(run)
    assert {k: st[k] for k in expect} == expect and st["http_reachable"] == "pass"
    assert run["certificate"]["sha256"] == sha256_hex(crt)


def test_check_host_outside_cluster_no_tls():
    port = free_port()  # nothing listens
    run = runner.check_host(cfg_for(resolve={HX: "127.0.0.1"}), FakeKube(), HX, port)
    st = statuses(run)
    assert st["tls_match"] == "fail" and st["secret_validity"] == "skip" and st["http_reachable"] == "fail"
    assert run["certificate"] is None


def test_check_host_outside_cluster_dns_fail(monkeypatch):
    monkeypatch.setattr(checks, "_getaddrinfo", lambda h, p: (_ for _ in ()).throw(socket.gaierror("nope")))
    run = runner.check_host(cfg_for(), FakeKube(), HX)
    assert statuses(run) == {"secret_present": "skip", "secret_validity": "skip", "dns_resolve": "fail",
                             "tls_match": "skip", "http_reachable": "skip", "alert_present": "skip"}
    assert run["targets"][0]["status"] == "fail" and run["certificate"] is None


def test_check_host_discovery_error_raises():
    with pytest.raises(RuntimeError):
        runner.check_host(cfg_for(), FakeKube(fail={"ingresses": RuntimeError("HTTP 403")}), HX)


# --- targets, run filter -------------------------------------------------------------------------

def test_list_targets(pki):
    gw = {"metadata": {"namespace": "gw", "name": "public"}, "spec": {"listeners": [
        {"name": "https", "protocol": "HTTPS", "hostname": "shop.example.test",
         "tls": {"certificateRefs": [{"name": "s1"}, {"name": "s2"}]}}]}}
    kube = FakeKube(ingresses=[ingress("web", "app", [{"hosts": [H2, H1], "secretName": "a-tls"}])], gateways=[gw])
    out = runner.list_targets(kube)
    assert out == [  # sorted by host, one entry per object + host (two Secrets → one entry), no Secret names
        {"kind": "Ingress", "namespace": "web", "name": "app", "host": H1},
        {"kind": "Ingress", "namespace": "web", "name": "app", "host": H2},
        {"kind": "Gateway", "namespace": "gw", "name": "public", "host": "shop.example.test"},
    ]


def test_run_hosts_filter(cluster):
    kube, cfg, _, _ = cluster
    run = runner.run(cfg, kube, hosts=[H2, "nothing.example.test"]).run
    assert {f["target"]["host"] for f in run["findings"]} == {H2} and len(run["targets"]) == 1
    assert runner.run(cfg, kube, hosts=[]).run["findings"] == []


# --- HTTP API (real uvicorn, also serves /mcp) ---------------------------------------------------

@pytest.fixture
def api(cluster):
    import uvicorn

    kube, cfg, srv, c1 = cluster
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
    yield f"http://127.0.0.1:{port}", svc, srv
    server.should_exit = True
    th.join(5)


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, method=method, data=body)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_api_targets(api):
    base, _, _ = api
    code, body = call(base + "/api/v1/targets")
    assert code == 200 and [t["host"] for t in json.loads(body)["targets"]] == [H1, H2]
    assert_no_secrets(json.loads(body))


def test_api_check_host(api):
    base, svc, srv = api
    code, body = call(base + "/api/v1/check-host", "POST", json.dumps({"host": HX, "port": srv.port}).encode())
    run = json.loads(body)
    assert code == 200 and run["certificate"]["source"] == "server" and statuses(run)["tls_match"] == "pass"
    assert_no_secrets(run)
    code, body = call(base + "/api/v1/check-host", "POST", json.dumps({"host": H1.upper(), "port": srv.port}).encode())
    assert code == 200 and statuses(json.loads(body))["secret_present"] == "pass"
    assert svc.last is None  # check-host does not touch the metrics snapshot


@pytest.mark.parametrize("body", [
    b"", b"not json", b"[1]", b'{"port": 443}', b'{"host": 5}', b'{"host": "a_b.cz"}', b'{"host": "*.a.cz"}',
    b'{"host": "a.cz", "port": 0}', b'{"host": "a.cz", "port": 70000}', b'{"host": "a.cz", "port": "443"}',
    json.dumps({"host": "a" * 254}).encode(),
])
def test_api_check_host_bad_input(api, body):
    base, _, _ = api
    code, out = call(base + "/api/v1/check-host", "POST", body)
    assert code == 400 and "error" in json.loads(out)


def test_api_run_hosts(api):
    base, svc, _ = api
    code, body = call(base + "/api/v1/run", "POST", json.dumps({"hosts": [H1]}).encode())
    assert code == 200 and {f["target"]["host"] for f in json.loads(body)["findings"]} == {H1}
    assert svc.last is None  # filtered run does not replace the metrics snapshot
    assert_no_secrets(json.loads(body))
    for bad in (b'{"hosts": "a.cz"}', b'{"hosts": [1]}', b'{"hosts": ["a_b"]}'):
        assert call(base + "/api/v1/run", "POST", bad)[0] == 400


def test_api_errors_are_500(api):
    base, svc, _ = api
    svc.kube.fail = {"ingresses": RuntimeError("HTTP 403 Forbidden")}
    assert call(base + "/api/v1/targets")[0] == 500
    code, body = call(base + "/api/v1/check-host", "POST", json.dumps({"host": HX}).encode())
    assert code == 500 and "403" in json.loads(body)["error"]


def test_mcp_over_http_same_port(api):
    """/mcp (streamable HTTP) runs in the same app and port as the HTTP API."""
    base, _, srv = api

    async def go():
        async with Client(base + "/mcp") as c:
            names = {t.name for t in await c.list_tools()}
            r = await c.call_tool("cert_check_host", {"host": HX, "port": srv.port})
            return names, r.data

    names, data = asyncio.run(go())
    assert names == {"cert_list_targets", "cert_check_host", "cert_check_cluster"}
    assert data["certificate"]["source"] == "server"
    assert call(base + "/healthz") == (200, "ok")


# --- MCP tools (in memory) -----------------------------------------------------------------------

def test_mcp_tools(cluster):
    kube, cfg, srv, _ = cluster
    svc = Service(cfg, kube)

    async def go():
        async with Client(tools.create_mcp(svc)) as c:
            listed = await c.list_tools()
            out = {
                "targets": (await c.call_tool("cert_list_targets", {})).data,
                "host": (await c.call_tool("cert_check_host", {"host": H1, "port": srv.port})).data,
                "cluster": (await c.call_tool("cert_check_cluster", {})).data,
                "ns": (await c.call_tool("cert_check_cluster", {"namespace": "nothing-here"})).data,
                "bad_host": (await c.call_tool("cert_check_host", {"host": "-bad-"})).data,
                "bad_port": (await c.call_tool("cert_check_host", {"host": H1, "port": 0})).data,
                "bad_ns": (await c.call_tool("cert_check_cluster", {"namespace": "Bad_NS"})).data,
            }
            return listed, out

    listed, out = asyncio.run(go())
    assert {t.name for t in listed} == {"cert_list_targets", "cert_check_host", "cert_check_cluster"}
    assert all("secret" in (t.description or "").lower() for t in listed)
    assert [t["host"] for t in out["targets"]["targets"]] == [H1, H2]
    assert statuses(out["host"])["tls_match"] == "pass" and out["host"]["certificate"]["source"] == "server"
    assert len(out["cluster"]["findings"]) == 12 and len(out["cluster"]["targets"]) == 2
    assert svc.last is not None  # full cluster run = same as POST /api/v1/run, updates /metrics
    assert out["ns"]["findings"] == []
    assert all("error" in out[k] for k in ("bad_host", "bad_port", "bad_ns"))
    for k in ("targets", "host", "cluster"):
        assert_no_secrets(out[k])


def test_mcp_discovery_error_is_reported(cluster):
    kube, cfg, _, _ = cluster
    kube.fail = {"ingresses": RuntimeError("HTTP 403 Forbidden")}

    async def go():
        async with Client(tools.create_mcp(Service(cfg, kube))) as c:
            return (await c.call_tool("cert_list_targets", {})).data

    assert "403" in asyncio.run(go())["error"]


def test_trim_evidence():
    run = {"findings": [{"evidence": [{"source": "tls", "query": "q", "result": "x" * 5000}]}]}
    assert len(tools.trim_evidence(run)["findings"][0]["evidence"][0]["result"]) == 2000
