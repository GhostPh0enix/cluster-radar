"""HTTP API (spec 01/20): POST /api/v1/run, GET /healthz, GET /metrics. Port 8080."""

import contextlib
import json
import logging
import re
import threading
import time

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import metrics, runner
from .config import Config

log = logging.getLogger("cert_check")

NS_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")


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

    def run(self, namespace: str | None = None) -> runner.RunResult:
        with self._lock:
            t0 = time.monotonic()
            rr = runner.run(self.cfg, self.kube, namespace)
            # Metrics come only from full runs: a namespace-only run must not drop other hosts' series.
            if namespace is None:
                self.last, self.last_ts, self.last_duration = rr, time.time(), time.monotonic() - t0
            return rr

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


def create_app(svc: Service, scheduler: bool = True) -> Starlette:
    async def run_endpoint(request: Request) -> Response:
        body = await request.body()
        try:
            data = json.loads(body) if body.strip() else {}
            if not isinstance(data, dict):
                raise ValueError("body must be a JSON object")
            ns = data.get("namespace")
            if ns is not None and (not isinstance(ns, str) or not NS_RE.match(ns)):
                raise ValueError("namespace must be null or a valid namespace name")
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        try:
            rr = await run_in_threadpool(svc.run, ns)
        except Exception as e:
            log.exception("run failed")
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)
        return JSONResponse(rr.run)

    async def healthz(request: Request) -> Response:
        return PlainTextResponse("ok")

    async def metrics_endpoint(request: Request) -> Response:
        return Response(svc.metrics_text(), media_type=metrics.CONTENT_TYPE)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        if scheduler:
            svc.start_scheduler()
        yield
        svc.stop()

    return Starlette(
        routes=[
            Route("/api/v1/run", run_endpoint, methods=["POST"]),
            Route("/healthz", healthz, methods=["GET"]),
            Route("/metrics", metrics_endpoint, methods=["GET"]),
        ],
        lifespan=lifespan,
    )
