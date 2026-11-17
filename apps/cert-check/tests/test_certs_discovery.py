from datetime import timedelta

import pytest
from conftest import NOW, FakeKube, ingress

from cert_check import certs, discovery
from cert_check.config import Config, parse_resolve


@pytest.mark.parametrize("host,pattern,ok", [
    ("a.example.cz", "a.example.cz", True),
    ("A.Example.CZ", "a.example.cz", True),
    ("a.example.cz.", "a.example.cz", True),
    ("a.example.cz", "*.example.cz", True),
    ("example.cz", "*.example.cz", False),
    ("x.a.example.cz", "*.example.cz", False),
    ("a.example.cz", "*.other.cz", False),
    ("*.example.cz", "*.example.cz", True),
    ("*.example.cz", "a.example.cz", False),
])
def test_host_matches(host, pattern, ok):
    assert certs.host_matches(host, pattern) is ok


def test_days_left_rounds_down(pki):
    crt, _ = pki.cert(["a.test"], days=30)  # notAfter = now + 30 d + 1 h
    c = certs.leaf(certs.load_chain(crt))
    assert certs.days_left(c, NOW) == 30
    assert certs.days_left(c, NOW + timedelta(hours=2)) == 29
    assert certs.days_left(c, NOW + timedelta(days=31)) < 0


def test_leaf_picks_non_ca(pki):
    crt, _ = pki.cert(["a.test"])
    chain = certs.load_chain(pki.ca_pem + crt)
    assert certs.san_dns_names(certs.leaf(chain)) == ["a.test"]


def test_load_chain_errors():
    with pytest.raises(certs.CertError):
        certs.load_chain(b"garbage")


def test_parse_resolve():
    assert parse_resolve("A.test=172.18.0.10, b.test=::1,") == {"a.test": "172.18.0.10", "b.test": "::1"}
    assert parse_resolve(None) == {}
    for bad in ["a.test", "a.test=", "=1.2.3.4", "a.test=999.1.1.1"]:
        with pytest.raises(ValueError):
            parse_resolve(bad)


def test_config_from_env():
    c = Config.from_env({"CERT_CHECK_RESOLVE": "a=1.2.3.4", "CERT_CHECK_INTERVAL_S": "0", "PORT": "9000"})
    assert c.resolve == {"a": "1.2.3.4"} and c.interval_s == 0 and c.port == 9000 and c.tls_port == 443
    with pytest.raises(ValueError):
        Config.from_env({"CERT_CHECK_CONCURRENCY": "0"})


# --- discovery ----------------------------------------------------------------------------------

def gw(ns, name, listeners):
    return {"metadata": {"namespace": ns, "name": name}, "spec": {"listeners": listeners}}


def route(ns, name, hostnames, parent_refs):
    return {"metadata": {"namespace": ns, "name": name}, "spec": {"hostnames": hostnames, "parentRefs": parent_refs}}


def https(name, hostname=None, refs=None, mode=None, port=443):
    tls = {"certificateRefs": refs if refs is not None else [{"name": f"{name}-tls"}]}
    if mode:
        tls["mode"] = mode
    lst = {"name": name, "protocol": "HTTPS", "port": port, "tls": tls}
    if hostname:
        lst["hostname"] = hostname
    return lst


def tuples(targets):
    return [(t.kind, t.namespace, t.name, t.host, t.secret_namespace, t.secret_name) for t in targets]


def test_ingress_targets():
    ing = ingress("web", "app", [
        {"hosts": ["A.example.cz", "b.example.cz"], "secretName": "app-tls"},
        {"hosts": ["c.example.cz"]},  # no secretName -> controller default cert, skipped
        {"secretName": "x"},          # no hosts
    ])
    assert tuples(discovery.from_ingresses([ing])) == [
        ("Ingress", "web", "app", "a.example.cz", "web", "app-tls"),
        ("Ingress", "web", "app", "b.example.cz", "web", "app-tls"),
    ]


def test_gateway_listener_with_hostname_and_cross_ns_ref():
    g = gw("infra", "public", [
        https("a", "a.example.cz"),
        https("b", "b.example.cz", refs=[{"name": "b-tls", "namespace": "certs"}]),
        {"name": "http", "protocol": "HTTP", "port": 80, "hostname": "a.example.cz"},
        https("pt", "pt.example.cz", mode="Passthrough"),
        https("other", "o.example.cz", refs=[{"name": "x", "kind": "ConfigMap", "group": ""}]),
    ])
    assert tuples(discovery.from_gateways([g], [])) == [
        ("Gateway", "infra", "public", "a.example.cz", "infra", "a-tls"),
        ("Gateway", "infra", "public", "b.example.cz", "certs", "b-tls"),
    ]


def test_gateway_listener_without_hostname_uses_attached_routes():
    g = gw("infra", "public", [https("main"), https("alt", port=8443)])
    routes = [
        # r1 attaches to both listeners, r2 only to "main", r3 only to port 8443
        route("app1", "r1", ["one.example.cz"], [{"name": "public", "namespace": "infra"}]),
        route("app2", "r2", ["two.example.cz"], [{"name": "public", "namespace": "infra", "sectionName": "main"}]),
        route("app3", "r3", ["three.example.cz"], [{"name": "public", "namespace": "infra", "port": 8443}]),
        route("app4", "r4", ["x.example.cz"], [{"name": "public"}]),  # ns app4 != infra
        route("infra", "r5", ["five.example.cz"], [{"name": "public"}]),  # same ns
        route("app6", "r6", ["six.example.cz"], [{"name": "public", "namespace": "infra", "kind": "Service"}]),
    ]
    got = {(t.host, t.secret_name) for t in discovery.from_gateways([g], routes)}
    assert got == {
        ("one.example.cz", "main-tls"), ("two.example.cz", "main-tls"), ("five.example.cz", "main-tls"),
        ("one.example.cz", "alt-tls"), ("three.example.cz", "alt-tls"), ("five.example.cz", "alt-tls"),
    }


def test_two_certificate_refs_two_targets():
    g = gw("infra", "public", [https("a", "a.example.cz", refs=[{"name": "rsa"}, {"name": "ecdsa"}])])
    assert [t.secret_name for t in discovery.from_gateways([g], [])] == ["rsa", "ecdsa"]


def test_dedupe_and_discover_namespace_filter():
    kube = FakeKube(
        ingresses=[
            ingress("web", "a", [{"hosts": ["a.cz"], "secretName": "s"}]),
            ingress("web", "a2", [{"hosts": ["a.cz"], "secretName": "s"}]),  # duplicate pair
            ingress("other", "b", [{"hosts": ["b.cz"], "secretName": "s"}]),
        ],
        gateways=[gw("web", "g", [https("l")])],
        httproutes=[route("app", "r", ["c.cz"], [{"name": "g", "namespace": "web"}])],
    )
    got = discovery.discover(kube, "web")
    assert [(t.name, t.host) for t in got] == [("a", "a.cz"), ("g", "c.cz")]
    assert ("httproutes", None) in kube.calls  # routes from all namespaces


def test_no_gateways_no_route_listing():
    kube = FakeKube(ingresses=[])
    assert discovery.discover(kube) == []
    assert ("httproutes", None) not in kube.calls
