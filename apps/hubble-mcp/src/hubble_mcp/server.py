"""FastMCP server: streamable HTTP on /mcp, GET /healthz."""

import asyncio

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from . import logs, service
from .config import Config


def create_server(cfg: Config) -> FastMCP:
    mcp = FastMCP("hubble-mcp")

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @mcp.tool
    async def hubble_flows(
        src_namespace: str,
        src_pod: str | None = None,
        *,
        dst_namespace: str,
        dst_pod: str | None = None,
        dst_port: int | None = None,
        verdict: str | None = None,
        since: str = "5m",
        limit: int = 500,
    ) -> dict:
        """Network flows between two namespaces/pods, aggregated by src, dst, port, verdict, drop reason.

        src_pod/dst_pod are pod name prefixes. verdict is FORWARDED, DROPPED or ERROR. since is a duration (30s, 5m, 1h).
        limit caps the newest flows considered. Returns {"error": ...} on failure.
        """
        return await asyncio.to_thread(
            service.hubble_flows, cfg, src_namespace, src_pod, dst_namespace,
            dst_pod, dst_port, verdict, since, limit,
        )

    @mcp.tool
    async def hubble_drops(namespace: str, since: str = "15m") -> dict:
        """DROPPED flows where namespace is source or destination, grouped by src, dst, port, drop reason.

        Returns {"error": ...} on failure.
        """
        return await asyncio.to_thread(service.hubble_drops, cfg, namespace, since)

    return mcp


def main() -> None:
    logs.setup()
    cfg = Config.from_env()
    create_server(cfg).run(
        transport="http", host="0.0.0.0", port=cfg.port, path="/mcp", show_banner=False,
        uvicorn_config={"log_config": None},
    )
