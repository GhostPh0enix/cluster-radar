"""Spec 02: logs are JSON lines on stdout, including FastMCP's own startup messages."""

import json
import logging

from hubble_mcp import logs


def test_fastmcp_logger_goes_through_json(capsys):
    logs.setup()
    logging.getLogger("fastmcp.server").info("Starting MCP server 'hubble-mcp'")
    line = capsys.readouterr().out.strip().splitlines()[-1]
    obj = json.loads(line)
    assert obj["logger"] == "fastmcp.server"
    assert obj["msg"].startswith("Starting MCP server")
