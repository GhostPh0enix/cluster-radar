import json

import httpx
from fastmcp import Client

from conftest import FIXTURES
from scrape_check import cli
from scrape_check.config import Config
from scrape_check.server import create_server


def test_cli_prints_run_json(capsys):
    rc = cli.main(["--namespace", "scn-05", "--service", "podinfo", "--fixtures", str(FIXTURES), "--compact"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["module"] == "scrape-check"
    assert [f["status"] for f in out["findings"]][6] == "fail"


def test_cli_invalid_input_exit_2(capsys):
    assert cli.main(["--namespace", "Bad_NS", "--service", "podinfo", "--fixtures", str(FIXTURES)]) == 2
    assert capsys.readouterr().out == ""


def test_config_from_env():
    cfg = Config.from_env({"PROMETHEUS_URL": "http://p:9090/", "PROMETHEUS_CR": "mon/p", "PORT": "9000"})
    assert cfg.prometheus_url == "http://p:9090" and cfg.prometheus_cr_ref == ("mon", "p") and cfg.port == 9000
    assert Config.from_env({}).prometheus_cr == "monitoring/kps-kube-prometheus-stack-prometheus"


async def test_mcp_tool(kube, prom):
    async with Client(create_server(Config(), kube, prom)) as c:
        assert {t.name for t in await c.list_tools()} == {"scrape_check"}
        r = await c.call_tool("scrape_check", {"namespace": "scn-07", "service": "podinfo"})
        statuses = {f["check"]: f["status"] for f in r.data["findings"]}
        assert statuses["target_healthy"] == "fail"
        r = await c.call_tool("scrape_check", {"namespace": "scn-07", "service": "--all"})
        assert "error" in r.data


async def test_healthz(kube, prom):
    app = create_server(Config(), kube, prom).http_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/healthz")).text == "ok"


async def test_http_check_for_web(kube, prom):
    app = create_server(Config(), kube, prom).http_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/v1/check", json={"namespace": "scn-10", "service": "podinfo"})
        assert r.status_code == 200
        statuses = {f["check"]: f["status"] for f in r.json()["findings"]}
        assert statuses["endpoints_ready"] == "fail"
        assert (await c.post("/api/v1/check", json={"namespace": "scn-10", "service": "--all"})).status_code == 400
        assert (await c.post("/api/v1/check", content=b"nope")).status_code == 400
