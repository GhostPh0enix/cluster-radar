import pytest
from fastmcp import Client

from conftest import flow_line
from hubble_mcp import service
from hubble_mcp.server import create_server


def test_flows_argv(fake_hubble):
    cfg = fake_hubble(stdout=flow_line() + "\n")
    out = service.hubble_flows(
        cfg, "monitoring", "prometheus", "scn-00", dst_port=9898, verdict="FORWARDED", since="10m"
    )
    assert out["total_flows"] == 1
    assert fake_hubble.args() == [
        "observe", "--server=relay.test:80", "--timeout=3s", "--output=jsonpb",
        "--from-pod=monitoring/prometheus", "--to-namespace=scn-00",
        "--to-port=9898", "--verdict=FORWARDED", "--since=10m",
    ]


def test_flows_namespace_only_argv(fake_hubble):
    cfg = fake_hubble()
    service.hubble_flows(cfg, "a", None, "b", dst_pod="x-")
    args = fake_hubble.args()
    assert "--from-namespace=a" in args and "--to-pod=b/x-" in args
    assert not any(a.startswith(("--verdict", "--to-port")) for a in args)


def test_drops_argv(fake_hubble):
    cfg = fake_hubble(stdout=flow_line(verdict="DROPPED", reason="POLICY_DENIED") + "\n")
    out = service.hubble_drops(cfg, "scn-07")
    assert out["groups"][0]["drop_reason"] == "POLICY_DENIED"
    assert fake_hubble.args()[-3:] == ["--namespace=scn-07", "--verdict=DROPPED", "--since=15m"]


def test_limit_keeps_newest(fake_hubble):
    lines = [flow_line(src=f"p{i}", time=f"2026-11-23T10:00:0{i}Z") for i in range(5)]
    cfg = fake_hubble(stdout="\n".join(lines) + "\n")
    out = service.hubble_flows(cfg, "demo", None, "demo", limit=2)
    assert out["total_flows"] == 2
    assert {g["src"] for g in out["groups"]} == {"demo/p3", "demo/p4"}


@pytest.mark.parametrize("kwargs", [
    {"src_namespace": "--all"},
    {"dst_namespace": "a b"},
    {"src_pod": "--verdict=DROPPED"},
    {"dst_pod": "a/b"},
    {"dst_port": 70000},
    {"verdict": "AUDIT"},
    {"since": "5m --all"},
    {"limit": 0},
])
def test_invalid_input_never_runs_cli(fake_hubble, kwargs):
    cfg = fake_hubble()
    base = {"src_namespace": "a", "dst_namespace": "b"}
    out = service.hubble_flows(cfg, **{**base, **kwargs})
    assert list(out) == ["error"]
    with pytest.raises(FileNotFoundError):
        fake_hubble.args()


def test_relay_off(fake_hubble):
    cfg = fake_hubble(stderr="rpc error: code = Unavailable desc = connection refused", code=1)
    out = service.hubble_flows(cfg, "monitoring", None, "scn-00")
    assert list(out) == ["error"] and "Unavailable" in out["error"]


def test_cli_missing(tmp_path):
    from hubble_mcp.config import Config
    out = service.hubble_drops(Config(hubble_bin=str(tmp_path / "nope")), "demo")
    assert "not found" in out["error"]


def test_timeout(fake_hubble):
    cfg = fake_hubble(sleep=5)
    cfg = type(cfg)(**{**cfg.__dict__, "timeout_s": 1})
    assert "timed out" in service.hubble_drops(cfg, "demo")["error"]


def test_bad_json_output(fake_hubble):
    out = service.hubble_drops(fake_hubble(stdout="garbage\n"), "demo")
    assert "invalid JSON" in out["error"]


def test_empty_output(fake_hubble):
    assert service.hubble_flows(fake_hubble(), "a", None, "b") == {"total_flows": 0, "groups": []}


async def test_mcp_tools_end_to_end(fake_hubble):
    cfg = fake_hubble(stdout=flow_line(verdict="DROPPED", reason="POLICY_DENIED") + "\n")
    async with Client(create_server(cfg)) as c:
        names = {t.name for t in await c.list_tools()}
        assert names == {"hubble_flows", "hubble_drops"}
        r = await c.call_tool(
            "hubble_flows", {"src_namespace": "demo", "dst_namespace": "demo", "verdict": "DROPPED"}
        )
        assert r.data["groups"][0]["drop_reason"] == "POLICY_DENIED"
        r = await c.call_tool("hubble_flows", {"src_namespace": "--all", "dst_namespace": "demo"})
        assert "error" in r.data


async def test_healthz(fake_hubble):
    import httpx
    app = create_server(fake_hubble()).http_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/healthz")).text == "ok"


def test_limit_sorts_unordered_input(fake_hubble):
    times = ["2026-11-23T10:00:03Z", "2026-11-23T10:00:00.5Z", "2026-11-23T10:00:04.000000001Z",
             "2026-11-23T10:00:01Z", "2026-11-23T10:00:02.250Z"]
    lines = [flow_line(src=f"p{i}", time=t) for i, t in enumerate(times)]
    cfg = fake_hubble(stdout="\n".join(lines) + "\n")
    out = service.hubble_flows(cfg, "demo", None, "demo", limit=2)
    assert {g["src"] for g in out["groups"]} == {"demo/p0", "demo/p2"}


def test_spec_positional_order(fake_hubble):
    cfg = fake_hubble()
    service.hubble_flows(cfg, "monitoring", "prometheus", "scn-00", dst_port=9898)
    args = fake_hubble.args()
    assert "--from-pod=monitoring/prometheus" in args and "--to-namespace=scn-00" in args
