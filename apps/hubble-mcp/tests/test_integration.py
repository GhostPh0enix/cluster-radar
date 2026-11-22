"""Live tests against a reachable relay. Run: HUBBLE_MCP_IT=1 HUBBLE_RELAY=localhost:4245 (port-forward)."""

import os
import shutil
import subprocess

import pytest
from fastmcp import Client

from hubble_mcp.config import Config
from hubble_mcp.server import create_server

pytestmark = pytest.mark.integration


def _relay_reachable(cfg: Config) -> bool:
    if os.environ.get("HUBBLE_MCP_IT") != "1" or not shutil.which(cfg.hubble_bin):
        return False
    try:
        r = subprocess.run(
            [cfg.hubble_bin, "status", f"--server={cfg.relay}", "--timeout=3s"],
            capture_output=True, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


CFG = Config.from_env()
live = pytest.mark.skipif(not _relay_reachable(CFG), reason="set HUBBLE_MCP_IT=1 with reachable relay and hubble CLI")


async def call(cfg, scn, **extra):
    args = {"src_namespace": "monitoring", "src_pod": "prometheus", "dst_namespace": scn, "dst_port": 9898, **extra}
    async with Client(create_server(cfg)) as c:
        return (await c.call_tool("hubble_flows", args)).data


@live
@pytest.mark.parametrize("scn,verdict", [("scn-00", "FORWARDED"), ("scn-09", "FORWARDED")])
async def test_forwarded(scn, verdict):
    out = await call(CFG, scn)
    assert "error" not in out
    fw = [g for g in out["groups"] if g["verdict"] == verdict]
    assert fw and sum(g["count"] for g in fw) > 0


@live
async def test_s07_policy_denied():
    out = await call(CFG, "scn-07")
    assert any(g["verdict"] == "DROPPED" and g["drop_reason"] == "POLICY_DENIED" for g in out["groups"])


async def test_relay_off():
    cfg = Config(relay="127.0.0.1:1", hubble_bin=CFG.hubble_bin, timeout_s=10)
    if os.environ.get("HUBBLE_MCP_IT") != "1" or not shutil.which(cfg.hubble_bin):
        pytest.skip("set HUBBLE_MCP_IT=1 with hubble CLI installed")
    out = await call(cfg, "scn-00")
    assert "error" in out


@live
async def test_counts_not_capped_at_20():
    """Verifies --since without --last is not limited to 20 flows per node (unverified until run on kind)."""
    out = await call(CFG, "scn-00", since="15m", limit=5000)
    assert "error" not in out and out["total_flows"] > 20
