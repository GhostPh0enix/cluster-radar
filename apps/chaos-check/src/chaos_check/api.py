"""HTTP API (spec 60, 61).

GET /api/v1/scenarios, POST /api/v1/validate, GET /api/v1/nodes, POST /api/v1/run, GET /api/v1/runs[/{id}], GET /healthz.

Běží nejvýš jeden běh (druhý start = 409). Běhy se drží v paměti (posledních 50), trvalý záznam ukládá web.
Před každým během a při startu se uklidí nody, které vyřadil (cordon) běh, jenž už neběží.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter, OrderedDict
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .clients import CORDON_ANNOTATION, ClientError, Cluster, HttpMonitoring, KubeCluster, Monitoring
from .config import Config
from .runner import Run
from .scenario import ScenarioError, allowed_namespaces, is_worker, load_catalog, node_problems, normalize, resolve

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
        self._thread: threading.Thread | None = None

    def scenarios(self) -> list[dict[str, Any]]:
        return load_catalog(self.cfg, self.cluster)

    def _busy(self) -> bool:
        """Běh trvá, dokud žije jeho vlákno (i úklid po `status: done` patří k běhu)."""
        return self._thread is not None and self._thread.is_alive()

    def validate(self, raw: Any, *, inline: bool = True) -> dict[str, Any]:
        """Normalizace + pravidla z Bezpečnosti + plán. Chyby = ScenarioError (→ 422)."""
        scenario, warnings = normalize(raw, self.cfg, default_source="user" if inline else "builtin",
                                       require_id=not inline)
        more, plan = resolve(scenario, self.cfg, self.cluster, self.monitoring)
        return {"scenario": scenario, "warnings": warnings + more, "plan": plan}

    def nodes(self) -> list[dict[str, Any]]:
        nodes = self.cluster.list_nodes()
        counts: Counter[str] = Counter()
        for ns in allowed_namespaces(self.cfg, self.cluster.namespaces()):
            counts.update(p.get("node") for p in self.cluster.list_pods(ns))
        return [{"name": n["name"], "ready": bool(n.get("ready")), "schedulable": not n.get("unschedulable"),
                 "pods_in_allowed": counts[n["name"]], "eligible": not node_problems(nodes, n["name"]),
                 "cordoned_by": (n.get("annotations") or {}).get(CORDON_ANNOTATION)}
                for n in sorted(nodes, key=lambda n: n["name"]) if is_worker(n)]

    def reconcile(self) -> list[str]:
        """Uncordon nodů s anotací cluster-radar/cordoned-by, jejichž běh už neběží (pád nebo restart chaos-check)."""
        active = self._active if self._busy() else None
        done = []
        for n in self.cluster.list_nodes():
            owner = (n.get("annotations") or {}).get(CORDON_ANNOTATION)
            if owner and owner != active:
                self.cluster.uncordon_node(n["name"])
                log.warning("node %s vrácen (uncordon), vyřadil ho běh %s, který už neběží", n["name"], owner)
                done.append(n["name"])
        return done

    def start(self, ref: str | dict[str, Any]) -> dict[str, Any]:
        """ref = id scénáře z katalogu, nebo inline scénář. KeyError = neexistuje, ScenarioError = neprošel
        validací, RuntimeError = už běží jiný běh."""
        if isinstance(ref, dict):
            raw, inline = ref, True
        else:
            raw, inline = next((s for s in self.scenarios() if s["id"] == ref), None), False
            if raw is None:
                raise KeyError(ref)
        if self._busy():
            raise RuntimeError("busy")
        try:
            self.reconcile()   # node po běhu, který nedoběhl úklid, by zkreslil validaci NodeFailure
        except ClientError as exc:
            log.warning("úklid nodů před během selhal: %s", exc)
        checked = self.validate(raw, inline=inline)
        checked["scenario"]["id"] = checked["scenario"]["id"] or "inline"
        with self._lock:
            if self._busy():
                raise RuntimeError("busy")
            run = self.run_factory(checked["scenario"], self.cfg, self.cluster, self.monitoring, plan=checked["plan"])
            self.runs[run.run_id] = run.state
            while len(self.runs) > 50:
                self.runs.popitem(last=False)
            self._active = run.run_id
            self._thread = threading.Thread(target=run.execute, name=f"chaos-{run.run_id[:8]}", daemon=True)
            self._thread.start()
        return run.state


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def create_app(service: Service) -> Starlette:
    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    async def scenarios(_: Request) -> JSONResponse:
        try:
            return JSONResponse(service.scenarios())
        except ClientError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

    async def validate(request: Request) -> JSONResponse:
        raw = (await _body(request)).get("scenario")
        if not isinstance(raw, dict):
            return JSONResponse({"errors": ["Tělo musí být {\"scenario\": {...}}."]}, status_code=422)
        try:
            return JSONResponse(service.validate(raw, inline=True))
        except ScenarioError as exc:
            return JSONResponse({"errors": exc.errors}, status_code=422)
        except ClientError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

    async def nodes(_: Request) -> JSONResponse:
        try:
            return JSONResponse(service.nodes())
        except ClientError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

    async def run(request: Request) -> JSONResponse:
        ref = (await _body(request)).get("scenario", "")
        if not isinstance(ref, dict):
            ref = str(ref)
        try:
            state = service.start(ref)
        except KeyError:
            return JSONResponse({"error": f"Scénář {ref!r} neexistuje."}, status_code=404)
        except ScenarioError as exc:
            return JSONResponse({"error": "Scénář neprošel validací.", "errors": exc.errors}, status_code=422)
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
        Route("/api/v1/validate", validate, methods=["POST"]),
        Route("/api/v1/nodes", nodes),
        Route("/api/v1/run", run, methods=["POST"]),
        Route("/api/v1/runs", runs),
        Route("/api/v1/runs/{run_id}", get_run),
    ])


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","msg":"%(message)s"}')
    cfg = Config.from_env()
    service = Service(cfg, KubeCluster(cfg), HttpMonitoring(cfg))
    try:
        service.reconcile()   # node vyřazený během, který přerušil pád nebo restart chaos-check
    except ClientError as exc:
        log.warning("úklid nodů při startu selhal: %s", exc)
    uvicorn.run(create_app(service), host="0.0.0.0", port=cfg.port, log_level="info")


if __name__ == "__main__":
    main()
