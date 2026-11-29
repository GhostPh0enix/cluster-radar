"""Offline backend over `scenarios/fixtures/` (cluster snapshot, see its README).

Same interface as `kube.Kube` and `prom.Prometheus`, so the checks run unchanged. Used by the tests,
by the baseline and by `scrape-check --fixtures DIR` (development without cluster access).

The snapshot has no `scrape_samples_scraped` series (SC8). FixturePrometheus derives it from the
exported targets: target up -> samples present, target down -> 0, no target -> no series. This mirrors
what Prometheus records for a scrape; it is not real data.
"""

import json
import re
from pathlib import Path

from .prom import PromError


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _items(obj) -> list[dict]:
    if obj is None:
        return []
    return obj.get("items") or [] if isinstance(obj, dict) else list(obj)


class FixtureKube:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.calls = 0
        self._dirs: dict[str, Path] = {}
        for d in sorted(p for p in self.root.iterdir() if p.is_dir()):
            ns = _load(d / "namespace.json")
            if ns:
                self._dirs[ns["metadata"]["name"]] = d

    @property
    def namespaces(self) -> list[str]:
        return list(self._dirs)

    def _ns_items(self, namespace: str, file: str) -> list[dict]:
        d = self._dirs.get(namespace)
        if d is None:
            return []
        out = []
        for i in _items(_load(d / file)):
            i.setdefault("metadata", {}).setdefault("namespace", namespace)
            out.append(i)
        return out

    def get_service(self, namespace: str, name: str) -> dict | None:
        self.calls += 1
        return next((s for s in self._ns_items(namespace, "services.json") if s["metadata"]["name"] == name), None)

    def list_endpointslices(self, namespace: str, service: str) -> list[dict]:
        self.calls += 1
        return [e for e in self._ns_items(namespace, "endpointslices.json")
                if (e["metadata"].get("labels") or {}).get("kubernetes.io/service-name") == service]

    def list_pods(self, namespace: str) -> list[dict]:
        self.calls += 1
        return self._ns_items(namespace, "pods.json")

    def get_namespace(self, name: str) -> dict | None:
        self.calls += 1
        d = self._dirs.get(name)
        return _load(d / "namespace.json") if d else None

    def _all(self, file: str) -> list[dict]:
        self.calls += 1
        return [i for ns in self._dirs for i in self._ns_items(ns, file)]

    def list_servicemonitors(self) -> list[dict]:
        return self._all("servicemonitors.json")

    def list_podmonitors(self) -> list[dict]:
        return self._all("podmonitors.json")

    def get_prometheus(self, namespace: str, name: str) -> dict | None:
        self.calls += 1
        cr = _load(self.root / "prometheus-cr.json")
        if cr and cr["metadata"].get("namespace") == namespace and cr["metadata"].get("name") == name:
            return cr
        return None


_LABEL = re.compile(r'(\w+)="([^"]*)"')


class FixturePrometheus:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.calls = 0
        data = _load(self.root / "prometheus-targets.json") or {}
        self._targets = data.get("data", data)

    def targets(self) -> dict:
        self.calls += 1
        return self._targets

    def query(self, q: str) -> list[dict]:
        self.calls += 1
        if "scrape_samples_scraped" not in q:
            raise PromError(f"fixtures: unsupported query {q!r}")
        want = dict(_LABEL.findall(q))
        active = [t for t in self._targets.get("activeTargets") or []
                  if all((t.get("labels") or {}).get(k) == v for k, v in want.items())]
        if not active:
            return []
        samples = "1" if any(t.get("health") == "up" for t in active) else "0"
        return [{"metric": {}, "value": [0, samples]}]
