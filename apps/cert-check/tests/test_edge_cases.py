"""Edge cases beyond spec 20 T1–T9: unusual servers, certificates, Kubernetes objects, API."""

import json
import socket
import socketserver
import ssl
import threading
import time
from datetime import timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from cert_check import discovery, runner
from cert_check.config import Config
from cert_check.discovery import Target
from conftest import NOW, FakeKube, _name, cfg_for, ingress, read_request, respond, run_with, tls_secret

H = "app.example.test"
T = Target("Ingress", "web", "app", H, "web", "app-tls")


def st(tr):
    return {f["check"]: f["status"] for f in tr.findings}


# ---------- odd servers -------------------------------------------------------------------------


def test_server_sends_chain_leaf_is_compared(raw, pki):
    tr, _ = run_with(raw, pki, respond(b"HTTP/1.1 200 OK\r\n\r\n"), chain_pem=pki.ca_pem)
    assert st(tr)["tls_match"] == "pass"


@pytest.mark.parametrize("resp,expected", [
    (b"HTTP/1.1 301 Moved\r\nLocation: /x\r\n\r\n", "pass"),
    (b"HTTP/1.1 401 Unauthorized\r\n\r\n", "pass"),
    (b"HTTP/1.1 499 Client\r\n\r\n", "pass"),
    (b"HTTP/1.1 500 Err\r\n\r\n", "fail"),
    (b"HTTP/1.1 502 Bad Gateway\r\n\r\n", "fail"),
    (b"HTTP/1.0 200 OK\r\n\r\n", "pass"),
    (b"HTTP/1.1 200\r\n\r\n", "pass"),              # no reason phrase (valid)
    (b"garbage\r\n\r\n", "fail"),
    (b"", "fail"),                                   # TLS ok, connection closed without answer
])
def test_http_responses(raw, pki, resp, expected):
    tr, _ = run_with(raw, pki, respond(resp))
    assert st(tr)["http_reachable"] == expected, tr.findings[4]["message"]


def test_h2_only_server(raw, pki):
    """Server that only accepts ALPN h2. Our client offers http/1.1 only."""
    tr, _ = run_with(raw, pki, respond(b"HTTP/1.1 200 OK\r\n\r\n"), alpn=["h2"])
    # Python servers with h2-only ALPN still complete the handshake without ALPN agreement.
    assert st(tr)["tls_match"] == "pass"


def test_ipv6_resolve(pki, tmp_path):
    if not socket.has_ipv6:
        pytest.skip("no ipv6")
    crt, key = pki.cert([H])
    (tmp_path / "c").write_bytes(crt)
    (tmp_path / "k").write_bytes(key)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "c", tmp_path / "k")

    class S6(socketserver.ThreadingTCPServer):
        address_family = socket.AF_INET6

    class Hd(socketserver.BaseRequestHandler):
        def handle(self):
            s = ctx.wrap_socket(self.request, server_side=True)
            read_request(s)
            s.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            s.close()
    try:
        srv = S6(("::1", 0), Hd)
    except OSError:
        pytest.skip("::1 not available")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    kube = FakeKube(secrets={("web", "app-tls"): tls_secret(crt)})
    cfg = Config(resolve={H: "::1"}, timeout_s=2, interval_s=0, tls_port=srv.server_address[1])
    tr = runner.check_target(T, kube, cfg)
    srv.shutdown()
    assert st(tr)["tls_match"] == "pass" and st(tr)["http_reachable"] == "pass"
    assert "[::1]" in tr.findings[3]["evidence"][0]["query"]


# ---------- odd certificates --------------------------------------------------------------------


def _cert(sans=None, cn=H, days=90, start=-1, ca=False, key=None, issuer_key=None):
    key = key or ec.generate_private_key(ec.SECP256R1())
    b = (x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(_name(cn)).public_key(key.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(NOW + timedelta(days=start)).not_valid_after(NOW + timedelta(days=days, hours=1))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if sans is not None:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), critical=False)
    c = b.sign(issuer_key or key, hashes.SHA256())
    return c.public_bytes(serialization.Encoding.PEM), key


def cc12(crt):
    tr = runner.check_target(T, FakeKube(secrets={("web", "app-tls"): tls_secret(crt)}), cfg_for(None, resolve={}))
    return tr


def test_cn_only_no_san_fails():
    crt, _ = _cert(sans=None, cn=H)
    assert st(cc12(crt))["secret_validity"] == "fail"


@pytest.mark.parametrize("days,expected", [(30, "pass"), (29, "warn"), (7, "warn"), (6, "fail"), (0, "fail")])
def test_validity_boundaries(days, expected):
    crt, _ = _cert(sans=[H], days=days)
    assert st(cc12(crt))["secret_validity"] == expected


def test_only_ca_cert_in_secret():
    crt, _ = _cert(sans=[H], ca=True)
    assert st(cc12(crt))["secret_present"] == "pass"  # falls back to first cert


def test_key_inside_tls_crt_is_ignored_and_not_leaked():
    crt, key = _cert(sans=[H])
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    tr = cc12(key_pem + crt)
    assert st(tr)["secret_present"] == "pass"
    out = json.dumps(tr.findings)
    assert "PRIVATE" not in out and key_pem.decode().splitlines()[1] not in out


def test_der_instead_of_pem_fails_cleanly():
    crt, _ = _cert(sans=[H])
    der = x509.load_pem_x509_certificate(crt).public_bytes(serialization.Encoding.DER)
    assert st(cc12(der))["secret_present"] == "fail"


def test_empty_tls_crt():
    assert st(cc12(b""))["secret_present"] == "fail"


def test_huge_san_list_evidence_is_truncated():
    sans = [H] + [f"h{i}.very-long-subdomain-name.example.test" for i in range(300)]
    crt, _ = _cert(sans=sans)
    tr = cc12(crt)
    for f in tr.findings:
        for e in f["evidence"]:
            assert len(e["result"]) <= 2000


@pytest.mark.parametrize("host", ["APP.Example.TEST", "app.example.test."])
def test_host_normalisation_from_ingress(host):
    ing = ingress("web", "app", [{"hosts": [host], "secretName": "app-tls"}])
    (t,) = discovery.from_ingresses([ing])
    assert t.host == H


def test_idn_punycode_host():
    host = "xn--bcher-kva.example.test"
    crt, _ = _cert(sans=[host])
    t = Target("Ingress", "web", "app", host, "web", "app-tls")
    tr = runner.check_target(t, FakeKube(secrets={("web", "app-tls"): tls_secret(crt)}), cfg_for(None, resolve={}))
    assert st(tr)["secret_validity"] == "pass"


def test_wildcard_listener_with_wildcard_cert():
    crt, _ = _cert(sans=["*.example.test"])
    t = Target("Gateway", "infra", "gw", "*.example.test", "web", "app-tls")
    tr = runner.check_target(t, FakeKube(secrets={("web", "app-tls"): tls_secret(crt)}), cfg_for(None, resolve={}))
    s = st(tr)
    assert s["secret_validity"] == "pass" and s["dns_resolve"] == "fail" and s["tls_match"] == "skip"


# ---------- discovery robustness, API ------------------------------------------------------------


def test_malformed_objects_do_not_crash():
    weird_ing = [{}, {"metadata": {"name": "x"}}, {"metadata": {"name": "y"}, "spec": None},
                 {"metadata": {"name": "z"}, "spec": {"tls": None}},
                 {"metadata": {"name": "w"}, "spec": {"tls": [{"hosts": None, "secretName": "s"}]}},
                 {"metadata": {"name": "v"}, "spec": {"tls": [{"hosts": ["", None, "ok.test"], "secretName": "s"}]}}]
    weird_gw = [{}, {"metadata": {"name": "g"}, "spec": {"listeners": None}},
                {"metadata": {"name": "g2"}, "spec": {"listeners": [
                    {"protocol": "HTTPS"},
                    {"protocol": "HTTPS", "tls": None},
                    {"protocol": "HTTPS", "tls": {"certificateRefs": None}}]}}]
    weird_rt = [{}, {"spec": {"parentRefs": None, "hostnames": None}}]
    got = discovery.discover(FakeKube(ingresses=weird_ing, gateways=weird_gw, httproutes=weird_rt))
    assert [(t.name, t.host) for t in got] == [("v", "ok.test")]


def test_ingress_without_namespace_defaults():
    ing = {"metadata": {"name": "a"}, "spec": {"tls": [{"hosts": ["a.test"], "secretName": "s"}]}}
    (t,) = discovery.from_ingresses([ing])
    assert t.namespace == "default" and t.secret_namespace == "default"


def test_concurrent_api_runs_are_serialised(pki, tls_server):
    from cert_check.api import Service
    crt, key = pki.cert([H])
    srv = tls_server(crt, key)
    kube = FakeKube(ingresses=[ingress("web", "a", [{"hosts": [H], "secretName": "app-tls"}])],
                    secrets={("web", "app-tls"): tls_secret(crt)})
    svc = Service(cfg_for(srv, resolve={H: "127.0.0.1"}), kube)
    out, errs = [], []

    def go():
        try:
            out.append(svc.run(None).run["run_id"])
        except Exception as e:
            errs.append(e)
    ths = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ths]
    [t.join(30) for t in ths]
    assert not errs and len(set(out)) == 5


def test_scheduler_survives_failing_run(pki):
    from cert_check.api import Service
    kube = FakeKube(fail={"ingresses": RuntimeError("API down")})
    svc = Service(Config(interval_s=1), kube)
    svc._stop.wait = lambda t: time.sleep(0.2) or svc._stop.is_set()
    th = svc.start_scheduler()
    time.sleep(0.6)
    kube.fail = {}
    time.sleep(0.6)
    svc.stop()
    assert th.is_alive() or svc.last is not None
    assert svc.last is not None, "scheduler stopped after a failing run"
