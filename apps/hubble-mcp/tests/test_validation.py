import pytest

from hubble_mcp import validation as v


@pytest.mark.parametrize("ok", ["a", "scn-07", "monitoring", "a" * 63])
def test_namespace_ok(ok):
    assert v.namespace(ok) == ok


@pytest.mark.parametrize("bad", ["", "-x", "x-", "Up", "a b", "a/b", "--all", "a=b", "a" * 64, None, 5, "a;b", "a\nb"])
def test_namespace_bad(bad):
    with pytest.raises(ValueError):
        v.namespace(bad)


@pytest.mark.parametrize("ok", ["prometheus", "prometheus-kps-prometheus-0", "coredns-", "a.b-c"])
def test_pod_prefix_ok(ok):
    assert v.pod_prefix(ok) == ok


@pytest.mark.parametrize("bad", ["", "-x", "--from-pod", "a/b", "A", "a b", "a=b", 3])
def test_pod_prefix_bad(bad):
    with pytest.raises(ValueError):
        v.pod_prefix(bad)


def test_pod_prefix_none():
    assert v.pod_prefix(None) is None


@pytest.mark.parametrize("ok", [1, 9898, 65535])
def test_port_ok(ok):
    assert v.port(ok) == ok


@pytest.mark.parametrize("bad", [0, -1, 65536, True, "80", 1.5])
def test_port_bad(bad):
    with pytest.raises(ValueError):
        v.port(bad)


@pytest.mark.parametrize("ok", ["30s", "5m", "1h", "1h30m", "15m"])
def test_since_ok(ok):
    assert v.since(ok) == ok


@pytest.mark.parametrize("bad", ["", "5", "m", "-5m", "0m", "5d", "--all", "5m --all", "5m\n", "1h30m10s5m", 5, None])
def test_since_bad(bad):
    with pytest.raises(ValueError):
        v.since(bad)


@pytest.mark.parametrize("ok", [1, 500, 5000])
def test_limit_ok(ok):
    assert v.limit(ok) == ok


@pytest.mark.parametrize("bad", [0, -1, 5001, True, "5"])
def test_limit_bad(bad):
    with pytest.raises(ValueError):
        v.limit(bad)


def test_verdict():
    assert v.verdict("DROPPED") == "DROPPED"
    assert v.verdict(None) is None
    for bad in ("dropped", "AUDIT", "DROPPED,FORWARDED", ""):
        with pytest.raises(ValueError):
            v.verdict(bad)
