"""HTTP API (spec 01/20/21) and MCP (spec 21) on one port 8080:
POST /api/v1/run, GET /api/v1/targets, POST /api/v1/check-host, GET /healthz, GET /metrics, /mcp."""

import contextlib
import json
import logging
import threading
import time

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route

from . import metrics, runner, tools, validate
from .config import Config

log = logging.getLogger("cert_check")


class Service:
    """Holds the last full run. Only one run at a time (manual or scheduled)."""

    def __init__(self, cfg: Config, kube):
        self.cfg = cfg
        self.kube = kube
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.last: runner.RunResult | None = None
        self.last_ts: float | None = None
        self.last_duration: float | None = None

    def run(self, namespace: str | None = None, hosts: list[str] | None = None) -> runner.RunResult:
        with self._lock:
            t0 = time.monotonic()
            rr = runner.run(self.cfg, self.kube, namespace, hosts=hosts)
            # Metrics come only from full runs: a filtered run must not drop other hosts' series.
            if namespace is None and hosts is None:
                self.last, self.last_ts, self.last_duration = rr, time.time(), time.monotonic() - t0
            return rr

    def targets(self) -> list[dict]:
        return runner.list_targets(self.kube)

    def check_host(self, host: str, port: int = 443) -> dict:
        # No run lock: one host is quick and must not wait for a scheduled run of the whole cluster.
        return runner.check_host(self.cfg, self.kube, host, port)

    def metrics_text(self) -> str:
        return metrics.render(self.last, self.last_ts, self.last_duration)

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.run(None)
            except Exception:
                log.exception("scheduled run failed")
            self._stop.wait(self.cfg.interval_s)

    def start_scheduler(self) -> threading.Thread | None:
        """Run at startup and then every CERT_CHECK_INTERVAL_S (0 = off), so /metrics and the alert
        work even if nobody calls the API."""
        if self.cfg.interval_s <= 0:
            return None
        th = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        th.start()
        return th

    def stop(self):
        self._stop.set()


async def _json_object(request: Request) -> dict:
    """Request body as a JSON object; empty body = {}. Raises ValueError (→ 400)."""
    body = await request.body()
    data = json.loads(body) if body.strip() else {}  # JSONDecodeError is a ValueError
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    return data


async def _call(what: str, fn, *args) -> Response:
    try:
        return JSONResponse(await run_in_threadpool(fn, *args))
    except Exception as e:
        log.exception(f"{what} failed")
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)


def create_app(svc: Service, scheduler: bool = True) -> Starlette:
    async def run_endpoint(request: Request) -> Response:
        try:
            data = await _json_object(request)
            ns = validate.namespace(data.get("namespace"))
            hosts = validate.hosts(data.get("hosts"))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return await _call("run", lambda: svc.run(ns, hosts).run)

    async def targets_endpoint(request: Request) -> Response:
        return await _call("targets", lambda: {"targets": svc.targets()})

    async def check_host_endpoint(request: Request) -> Response:
        try:
            data = await _json_object(request)
            host = validate.host(data.get("host"))
            port = validate.port(data.get("port", 443))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return await _call("check-host", svc.check_host, host, port)

    async def healthz(request: Request) -> Response:
        return PlainTextResponse("ok")

    async def metrics_endpoint(request: Request) -> Response:
        return Response(svc.metrics_text(), media_type=metrics.CONTENT_TYPE)

    # MCP (spec 21): streamable HTTP on /mcp, same process and port as the API and the scheduler.
    mcp_app = tools.create_mcp(svc).http_app(path="/mcp")

    @contextlib.asynccontextmanager
    async def lifespan(app):
        async with mcp_app.lifespan(mcp_app):  # starts the MCP session manager
            if scheduler:
                svc.start_scheduler()
            yield
            svc.stop()

    return Starlette(
        routes=[
            Route("/api/v1/run", run_endpoint, methods=["POST"]),
            Route("/api/v1/targets", targets_endpoint, methods=["GET"]),
            Route("/api/v1/check-host", check_host_endpoint, methods=["POST"]),
            Route("/healthz", healthz, methods=["GET"]),
            Route("/metrics", metrics_endpoint, methods=["GET"]),
            Mount("/", app=mcp_app),  # last: only /mcp lives there
        ],
        lifespan=lifespan,
    )
