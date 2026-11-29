"""FastMCP server: tool `scrape_check(namespace, service)`, streamable HTTP on /mcp, GET /healthz."""

import asyncio
import logging

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from . import logs, runner
from .config import Config

log = logging.getLogger("scrape_check")


def create_server(cfg: Config, kube, prom) -> FastMCP:
    mcp = FastMCP("scrape-check")

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @mcp.tool
    async def scrape_check(namespace: str, service: str) -> dict:
        """Deterministically walks the metrics scrape path of one Kubernetes Service (spec 30), read-only.

        Checks in order: SC1 service_exists, SC2 endpoints_ready, SC3 scrape_config_present (ServiceMonitor/
        PodMonitor selector), SC4 scrape_port_match, SC5 selected_by_prometheus (Prometheus CR selectors),
        SC6 target_active, SC7 target_healthy (lastError), SC8 series_present. Returns the run JSON (spec 01):
        `findings[]` with status pass/warn/fail/error/skip, message and evidence. The first `fail` is a clue,
        not the root cause. Returns {"error": ...} if the input is invalid.
        """
        try:
            return await asyncio.to_thread(runner.run, cfg, kube, prom, namespace, service)
        except ValueError as e:
            return {"error": str(e)}

    return mcp


def main() -> None:
    logs.setup()
    cfg = Config.from_env()
    from .cli import backends

    kube, prom = backends(cfg, None)
    log.info("starting", extra={"fields": {"port": cfg.port, "prometheus_url": cfg.prometheus_url,
                                           "prometheus_cr": cfg.prometheus_cr}})
    create_server(cfg, kube, prom).run(
        transport="http", host="0.0.0.0", port=cfg.port, path="/mcp", show_banner=False,
        uvicorn_config={"log_config": None},
    )
