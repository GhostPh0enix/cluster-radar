"""HTTP API (spec 60): GET /api/v1/scenarios, POST /api/v1/run, GET /api/v1/runs[/{id}], GET /healthz.

Běží nejvýš jeden běh (druhý start = 409). Běhy se drží v paměti (posledních 50), trvalý záznam ukládá web.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .clients import ClientError, Cluster, HttpMonitoring, KubeCluster, Monitoring
from .config import Config
from .runner import Run

log = logging.getLogger("chaos_check")


class Service:
    def __init__(self, cfg: Config, cluster: Cluster, monitoring: Monitoring, run_factory=Run):
        self.cfg = cfg
        self.cluster = cluster
        self.monitoring = monitoring
        self.run_factory = run_factory
        self.runs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._lock = threading.Lock()
        self._active: str | None = None

    def scenarios(self) -> list[dict[str, Any]]:
        return self.cluster.load_scenarios()

    def start(self, scenario_id: str) -> dict[str, Any]:
        scenario = next((s for s in self.scenarios() if s["id"] == scenario_id), None)
        if scenario is None:
            raise KeyError(scenario_id)
        with self._lock:
            if self._active and self.runs.get(self._active, {}).get("status") == "running":
                raise RuntimeError("busy")
            run = self.run_factory(scenario, self.cfg, self.cluster, self.monitoring)
            self.runs[run.run_id] = run.state
            while len(self.runs) > 50:
                self.runs.popitem(last=False)
            self._active = run.run_id
        threading.Thread(target=run.execute, name=f"chaos-{run.run_id[:8]}", daemon=True).start()
        return run.state


def create_app(service: Service) -> Starlette:
    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    async def scenarios(_: Request) -> JSONResponse:
        try:
            return JSONResponse(service.scenarios())
        except ClientError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

    async def run(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        sid = str((body or {}).get("scenario", ""))
        try:
            state = service.start(sid)
        except KeyError:
            return JSONResponse({"error": f"Scénář {sid!r} neexistuje."}, status_code=404)
        except RuntimeError:
            return JSONResponse({"error": "Už běží jiná porucha. Počkejte na její konec."}, status_code=409)
        except ClientError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)
        return JSONResponse({"run_id": state["run_id"], "status": state["status"]}, status_code=202)

    async def runs(_: Request) -> JSONResponse:
        return JSONResponse(list(reversed(service.runs.values())))

    async def get_run(request: Request) -> JSONResponse:
        state = service.runs.get(request.path_params["run_id"])
        if state is None:
            return JSONResponse({"error": "Běh neexistuje."}, status_code=404)
        return JSONResponse(state)

    return Starlette(routes=[
        Route("/healthz", healthz),
        Route("/api/v1/scenarios", scenarios),
        Route("/api/v1/run", run, methods=["POST"]),
        Route("/api/v1/runs", runs),
        Route("/api/v1/runs/{run_id}", get_run),
    ])


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","msg":"%(message)s"}')
    cfg = Config.from_env()
    service = Service(cfg, KubeCluster(cfg), HttpMonitoring(cfg))
    uvicorn.run(create_app(service), host="0.0.0.0", port=cfg.port, log_level="info")


if __name__ == "__main__":
    main()
