"""Spec 20, „Testy“ T1–T9 – without a cluster (local TLS server + fake Kubernetes).

The same cases run on kind via tests/e2e/run.sh.
"""

import pytest
from conftest import FakeKube, cfg_for, tls_secret

from cert_check import runner
from cert_check.discovery import Target

H = "app.example.test"
T = Target("Ingress", "web", "app", H, "web", "app-tls")


def statuses(tr):
    """CC1–CC5 (tabulka T1–T9). CC6 bez Prometheu je vždy skip, testuje ho test_alert_present.py."""
    out = {f["check"]: f["status"] for f in tr.findings}
    assert out.pop("alert_present") == "skip"
    return out


def run_one(kube, cfg, target=T):
    return runner.check_target(target, kube, cfg)


def setup(pki, tls_server, days=90, sans=(H,), start_days_ago=1, served=None, status=200):
    crt, key = pki.cert(list(sans), days=days, start_days_ago=start_days_ago)
    srv_crt, srv_key = served or (crt, key)
    srv = tls_server(srv_crt, srv_key, status=status)
    kube = FakeKube(secrets={("web", "app-tls"): tls_secret(crt)})
    return kube, cfg_for(srv, resolve={H: "127.0.0.1"}), srv


ALL_PASS = {c: "pass" for c in ["secret_present", "secret_validity", "dns_resolve", "tls_match", "http_reachable"]}


def test_t1_valid_90_days_all_pass(pki, tls_server):
    kube, cfg, srv = setup(pki, tls_server, days=90)
    tr = run_one(kube, cfg)
    assert statuses(tr) == ALL_PASS
    assert tr.overall == "pass"
    assert tr.message == "5/5 prošlo."
    # CC5 sent the right Host header and SNI went to the right place
    assert f"Host: {H}:{srv.port}" in srv.last_request


def test_t2_20_days_warn(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, days=20)
    tr = run_one(kube, cfg)
    assert statuses(tr) == {**ALL_PASS, "secret_validity": "warn"}
    assert tr.overall == "warn"
    assert tr.message == "4/5 prošlo. Pozor: secret_validity."
    assert "20 dní" in tr.findings[1]["message"]


def test_t3_5_days_fail(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, days=5)
    assert statuses(run_one(kube, cfg))["secret_validity"] == "fail"


def test_t4_expired_fail(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, days=-10, start_days_ago=100)
    tr = run_one(kube, cfg)
    assert statuses(tr)["secret_validity"] == "fail"
    assert "vypršel" in tr.findings[1]["message"]
    assert statuses(tr)["tls_match"] == "pass"  # the server serves exactly this (expired) cert


def test_t5_host_not_in_san_fail(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, sans=("other.example.test",))
    tr = run_one(kube, cfg)
    assert statuses(tr)["secret_validity"] == "fail"
    assert "není v SAN" in tr.findings[1]["message"]


def test_t6_secret_missing(pki, tls_server):
    _, cfg, _ = setup(pki, tls_server)
    tr = run_one(FakeKube(), cfg)
    s = statuses(tr)
    assert s["secret_present"] == "fail"
    assert s["secret_validity"] == "skip" and s["tls_match"] == "skip"
    assert s["dns_resolve"] == "pass" and s["http_reachable"] == "pass"


def test_t7_server_has_different_cert(pki, tls_server):
    other = pki.cert([H], days=90)
    kube, cfg, _ = setup(pki, tls_server, served=other)
    tr = run_one(kube, cfg)
    assert statuses(tr) == {**ALL_PASS, "tls_match": "fail"}
    ev = tr.findings[3]["evidence"]
    assert ev[0]["source"] == "tls" and ev[1]["source"] == "k8s"
    assert ev[0]["result"].split(",")[0] != ev[1]["result"]
    assert "notAfter=" in ev[0]["result"]  # spec: notAfter of the server certificate in evidence


def test_t8_host_does_not_resolve(pki, tls_server):
    t8 = Target("Ingress", "web", "app", "t8.invalid", "web", "app-tls")
    crt, _ = pki.cert(["t8.invalid"])
    kube = FakeKube(secrets={("web", "app-tls"): tls_secret(crt)})
    tr = run_one(kube, cfg_for(None, resolve={}), target=t8)
    s = statuses(tr)
    assert s["dns_resolve"] == "fail"
    assert s["tls_match"] == "skip" and s["http_reachable"] == "skip"
    assert s["secret_present"] == "pass" and s["secret_validity"] == "pass"


def test_t9_backend_503(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, status=503)
    tr = run_one(kube, cfg)
    assert statuses(tr) == {**ALL_PASS, "http_reachable": "fail"}
    assert "503" in tr.findings[4]["message"]


# --- extra edge cases ---------------------------------------------------------------------------

def test_handshake_fails(pki, tls_server):
    kube, cfg, srv = setup(pki, tls_server)
    srv.mode = "reset"
    s = statuses(run_one(kube, cfg))
    assert s["tls_match"] == "fail" and s["http_reachable"] == "fail"


def test_connection_refused(pki):
    from conftest import free_port

    from cert_check.config import Config

    crt, _ = pki.cert([H])
    kube = FakeKube(secrets={("web", "app-tls"): tls_secret(crt)})
    cfg = Config(resolve={H: "127.0.0.1"}, timeout_s=2, interval_s=0, tls_port=free_port())
    s = statuses(run_one(kube, cfg))
    assert s["tls_match"] == "fail" and s["http_reachable"] == "fail"


def test_404_is_reachable(pki, tls_server):
    kube, cfg, _ = setup(pki, tls_server, status=404)
    assert statuses(run_one(kube, cfg))["http_reachable"] == "pass"


def test_chain_in_secret_leaf_is_used(pki, tls_server):
    crt, key = pki.cert([H])
    srv = tls_server(crt, key)
    kube = FakeKube(secrets={("web", "app-tls"): tls_secret(pki.ca_pem + crt)})  # CA first on purpose
    tr = run_one(kube, cfg_for(srv, resolve={H: "127.0.0.1"}))
    assert statuses(tr)["tls_match"] == "pass"
    assert statuses(tr)["secret_validity"] == "pass"


@pytest.mark.parametrize("secret,expected", [
    (lambda crt: tls_secret(crt, type_="Opaque"), "fail"),
    (lambda crt: tls_secret(None), "fail"),
    (lambda crt: tls_secret(b"not a pem"), "fail"),
    (lambda crt: RuntimeError("HTTP 403 Forbidden"), "error"),
])
def test_cc1_variants(pki, tls_server, secret, expected):
    crt, key = pki.cert([H])
    srv = tls_server(crt, key)
    kube = FakeKube(secrets={("web", "app-tls"): secret(crt)})
    s = statuses(run_one(kube, cfg_for(srv, resolve={H: "127.0.0.1"})))
    assert s["secret_present"] == expected
    assert s["secret_validity"] == "skip" and s["tls_match"] == "skip"


def test_crash_in_check_becomes_error(pki, tls_server, monkeypatch):
    from cert_check import checks

    kube, cfg, _ = setup(pki, tls_server)
    monkeypatch.setattr(checks, "cc5_http_reachable", lambda *a: 1 / 0)
    tr = run_one(kube, cfg)
    assert statuses(tr)["http_reachable"] == "error"
    assert tr.findings[4]["confidence"] == "low"


def test_no_key_material_in_output(pki, tls_server):
    import json

    kube, cfg, _ = setup(pki, tls_server)
    out = json.dumps(run_one(kube, cfg).findings)
    assert "BEGIN" not in out and "PRIVATE" not in out


def test_not_yet_valid_fails(pki, tls_server):
    """Spec 20 CC2: notBefore in the future -> fail (clients reject such a certificate)."""
    kube, cfg, _ = setup(pki, tls_server, start_days_ago=-5)
    tr = run_one(kube, cfg)
    assert statuses(tr)["secret_validity"] == "fail"
    assert "ještě neplatí" in tr.findings[1]["message"]
