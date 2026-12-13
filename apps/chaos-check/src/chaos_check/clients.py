"""Adaptéry: Kubernetes (scénáře, služby, pody, nody, Chaos Mesh objekty), Prometheus, Alertmanager.

Do clusteru zapisuje jen `create_chaos` / `delete_chaos` / `force_remove_finalizers` (objekty poruchy)
a `cordon_node` / `uncordon_node` (NodeFailure). Kde smí, hlídá kód (`scenario.resolve`), ne RBAC.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Protocol

import httpx
import yaml

from .config import Config

log = logging.getLogger("chaos_check")

CHAOS_GROUP = "chaos-mesh.org"
CHAOS_VERSION = "v1alpha1"
PLURALS = {"PodChaos": "podchaos", "NetworkChaos": "networkchaos", "StressChaos": "stresschaos", "HTTPChaos": "httpchaos"}
# Porucha bez Chaos Mesh: běžný Kubernetes objekt (NetworkPolicy vynucuje Cilium). Na Talosu NetworkChaos
# nefunguje (Chaos Mesh potřebuje legacy iptables, Talos má jen nftables).
NATIVE = {"NetworkPolicy"}
KINDS = set(PLURALS) | NATIVE
OBJECT_LABELS = {"cluster-radar/chaos-check": "true"}
SCENARIOS_LABEL_SELECTOR = "cluster-radar/chaos-scenarios=true"
CORDON_ANNOTATION = "cluster-radar/cordoned-by"


class ClientError(RuntimeError):
    """Chyba volání. Zpráva je pro uživatele (česky)."""


class Cluster(Protocol):
    def read_scenarios(self, namespace: str, name: str) -> list[dict[str, Any]]: ...
    def list_scenario_configmaps(self, namespace: str) -> list[tuple[str, list[dict[str, Any]]]]: ...
    def namespaces(self) -> list[dict[str, Any]]: ...
    def get_service(self, namespace: str, name: str) -> dict[str, Any] | None: ...
    def list_pods(self, namespace: str, selector: dict[str, str] | None = None,
                  node: str | None = None) -> list[dict[str, Any]]: ...
    def list_nodes(self) -> list[dict[str, Any]]: ...
    def cordon_node(self, name: str, run_id: str) -> None: ...
    def uncordon_node(self, name: str) -> None: ...
    def create_chaos(self, kind: str, name: str, spec: dict[str, Any], namespace: str) -> None: ...
    def delete_chaos(self, kind: str, name: str, namespace: str) -> None: ...
    def chaos_status(self, kind: str, name: str, namespace: str) -> dict[str, Any]: ...
    def force_remove_finalizers(self, kind: str, name: str, namespace: str) -> None: ...


class Monitoring(Protocol):
    def rule_exists(self, alert: str) -> bool: ...
    def target_up(self, namespace: str, services: list[str]) -> dict[str, bool | None]: ...
    def alert_firing(self, alert: str, labels: dict[str, str] | None = None) -> bool: ...


def _parse_scenarios(text: str) -> list[dict[str, Any]]:
    data = yaml.safe_load(text or "") or {}
    items = data.get("scenarios") if isinstance(data, dict) else None
    return [s for s in items if isinstance(s, dict)] if isinstance(items, list) else []


class KubeCluster:
    def __init__(self, cfg: Config, core: Any = None, custom: Any = None, net: Any = None):
        from kubernetes import client, config

        if core is None:
            try:
                config.load_incluster_config()
            except config.ConfigException:
                config.load_kube_config()
        self.cfg = cfg
        self.core = core or client.CoreV1Api()
        self.custom = custom or client.CustomObjectsApi()
        self.net = net or client.NetworkingV1Api()
        self._api_exc = client.ApiException

    # ------------------------------------------------------------------ čtení

    def read_scenarios(self, namespace: str, name: str) -> list[dict[str, Any]]:
        try:
            cm = self.core.read_namespaced_config_map(name, namespace)
        except self._api_exc as exc:
            if exc.status == 404:
                # Čistý cluster bez K-chaos: žádné vestavěné scénáře, testy jdou dál z labelovaných ConfigMap a od agenta.
                log.info("ConfigMap se scénáři %s/%s neexistuje, vestavěné scénáře nejsou", namespace, name)
                return []
            raise ClientError(f"ConfigMap se scénáři {namespace}/{name} nejde načíst (HTTP {exc.status}).") from None
        try:
            return _parse_scenarios((cm.data or {}).get("scenarios.yaml") or "")
        except yaml.YAMLError:
            raise ClientError(f"ConfigMap {namespace}/{name}: scenarios.yaml není platný YAML.") from None

    def list_scenario_configmaps(self, namespace: str) -> list[tuple[str, list[dict[str, Any]]]]:
        try:
            cms = self.core.list_namespaced_config_map(namespace, label_selector=SCENARIOS_LABEL_SELECTOR).items
        except self._api_exc as exc:
            log.warning("ConfigMapy se scénáři v %s nejde vypsat (HTTP %s)", namespace, exc.status)
            return []
        out = []
        for cm in cms:
            try:
                out.append((cm.metadata.name, _parse_scenarios((cm.data or {}).get("scenarios.yaml") or "")))
            except yaml.YAMLError:
                log.warning("ConfigMap %s/%s: scenarios.yaml není platný YAML", namespace, cm.metadata.name)
        return out

    def namespaces(self) -> list[dict[str, Any]]:
        try:
            items = self.core.list_namespace().items
        except self._api_exc as exc:
            raise ClientError(f"Namespace nejde vypsat (HTTP {exc.status}).") from None
        return [{"name": n.metadata.name, "labels": n.metadata.labels or {},
                 "annotations": n.metadata.annotations or {}} for n in items]

    def get_service(self, namespace: str, name: str) -> dict[str, Any] | None:
        try:
            svc = self.core.read_namespaced_service(name, namespace)
        except self._api_exc as exc:
            if exc.status == 404:
                return None
            raise ClientError(f"Službu {namespace}/{name} nejde načíst (HTTP {exc.status}).") from None
        return {"name": name, "selector": dict(svc.spec.selector or {})}

    def list_pods(self, namespace: str, selector: dict[str, str] | None = None,
                  node: str | None = None) -> list[dict[str, Any]]:
        kw: dict[str, str] = {}
        if selector:
            kw["label_selector"] = ",".join(f"{k}={v}" for k, v in sorted(selector.items()))
        if node:
            kw["field_selector"] = f"spec.nodeName={node}"
        try:
            items = self.core.list_namespaced_pod(namespace, **kw).items
        except self._api_exc as exc:
            raise ClientError(f"Pody v {namespace} nejde vypsat (HTTP {exc.status}).") from None
        return [{"name": p.metadata.name, "namespace": namespace, "node": p.spec.node_name}
                for p in items if (p.status.phase or "") not in ("Succeeded", "Failed")]

    def list_nodes(self) -> list[dict[str, Any]]:
        try:
            items = self.core.list_node().items
        except self._api_exc as exc:
            raise ClientError(f"Nody nejde vypsat (HTTP {exc.status}).") from None
        out = []
        for n in items:
            conds = {c.type: c.status for c in (n.status.conditions or [])}
            out.append({"name": n.metadata.name, "labels": n.metadata.labels or {},
                        "annotations": n.metadata.annotations or {}, "ready": conds.get("Ready") == "True",
                        "unschedulable": bool(n.spec.unschedulable)})
        return out

    # ------------------------------------------------------------------ zápis

    def cordon_node(self, name: str, run_id: str) -> None:
        body = {"spec": {"unschedulable": True}, "metadata": {"annotations": {CORDON_ANNOTATION: run_id}}}
        try:
            self.core.patch_node(name, body)
        except self._api_exc as exc:
            raise ClientError(f"Node {name} nejde vyřadit (cordon, HTTP {exc.status}).") from None

    def uncordon_node(self, name: str) -> None:
        body = {"spec": {"unschedulable": False}, "metadata": {"annotations": {CORDON_ANNOTATION: None}}}
        try:
            self.core.patch_node(name, body)
        except self._api_exc as exc:
            raise ClientError(f"Node {name} nejde vrátit (uncordon, HTTP {exc.status}).") from None

    def create_chaos(self, kind: str, name: str, spec: dict[str, Any], namespace: str) -> None:
        if kind == "NetworkPolicy":
            np = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
                  "metadata": {"name": name, "namespace": namespace, "labels": OBJECT_LABELS}, "spec": spec}
            try:
                self.net.create_namespaced_network_policy(namespace, np)
            except self._api_exc as exc:
                raise ClientError(f"NetworkPolicy nejde vytvořit (HTTP {exc.status}).") from None
            return
        body = {
            "apiVersion": f"{CHAOS_GROUP}/{CHAOS_VERSION}",
            "kind": kind,
            "metadata": {"name": name, "namespace": namespace, "labels": OBJECT_LABELS},
            "spec": spec,
        }
        try:
            self.custom.create_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, namespace, PLURALS[kind], body)
        except self._api_exc as exc:
            raise ClientError(f"Poruchu {kind} nejde vytvořit (HTTP {exc.status}): {str(exc.body)[:300]}") from None

    def delete_chaos(self, kind: str, name: str, namespace: str) -> None:
        try:
            if kind == "NetworkPolicy":
                self.net.delete_namespaced_network_policy(name, namespace)
            else:
                self.custom.delete_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, namespace, PLURALS[kind], name)
        except self._api_exc as exc:
            if exc.status != 404:
                raise ClientError(f"Poruchu {kind}/{name} nejde smazat (HTTP {exc.status}).") from None

    def chaos_status(self, kind: str, name: str, namespace: str) -> dict[str, Any]:
        """exists, injected (porucha opravdu působí) a poslední zpráva Chaos Mesh."""
        try:
            if kind == "NetworkPolicy":
                self.net.read_namespaced_network_policy(name, namespace)
                return {"exists": True, "injected": True, "message": ""}
            obj = self.custom.get_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, namespace, PLURALS[kind], name)
        except self._api_exc as exc:
            if exc.status == 404:
                return {"exists": False, "injected": False, "message": ""}
            raise ClientError(f"Stav poruchy {kind}/{name} nejde zjistit (HTTP {exc.status}).") from None
        status = obj.get("status") or {}
        conds = {c.get("type"): c.get("status") for c in status.get("conditions") or []}
        messages = [
            ev.get("message", "")
            for rec in (status.get("experiment") or {}).get("containerRecords") or []
            for ev in (rec.get("events") or [])[-1:]
        ]
        return {"exists": True, "injected": conds.get("AllInjected") == "True",
                "message": "; ".join(m for m in messages if m)}

    def force_remove_finalizers(self, kind: str, name: str, namespace: str) -> None:
        """Jen pro poruchu, která se nikdy neprojevila: Chaos Mesh ji jinak nepustí (finalizer čeká na obnovu)."""
        if kind in NATIVE:
            return
        try:
            self.custom.patch_namespaced_custom_object(
                CHAOS_GROUP, CHAOS_VERSION, namespace, PLURALS[kind], name, {"metadata": {"finalizers": []}})
        except self._api_exc as exc:
            if exc.status != 404:
                raise ClientError(f"Finalizer poruchy {kind}/{name} nejde odebrat (HTTP {exc.status}).") from None


class HttpMonitoring:
    def __init__(self, cfg: Config, timeout: float = 10.0, http: httpx.Client | None = None):
        self.cfg = cfg
        self.http = http or httpx.Client(timeout=timeout)

    def _get(self, url: str, params: Any = None) -> Any:
        try:
            resp = self.http.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            raise ClientError(f"Dotaz na {url.split('/api')[0]} selhal: {type(exc).__name__}") from None

    def rule_exists(self, alert: str) -> bool:
        data = self._get(f"{self.cfg.prometheus_url}/api/v1/rules", {"type": "alert"})
        return any(
            r.get("name") == alert for g in data.get("data", {}).get("groups", []) for r in g.get("rules", [])
        )

    def target_up(self, namespace: str, services: list[str]) -> dict[str, bool | None]:
        """Za každou službu: True = up, False = down, None = žádná série (počítá se jako down).
        Jména jsou ověřená (DNS label), do regexu PromQL jdou bez escapování."""
        q = f'up{{namespace="{namespace}",service=~"{"|".join(services)}"}}'
        result = self._get(f"{self.cfg.prometheus_url}/api/v1/query", {"query": q}).get("data", {}).get("result", [])
        out: dict[str, bool | None] = {s: None for s in services}
        for r in result:
            svc = (r.get("metric") or {}).get("service")
            if svc in out:
                out[svc] = bool(out[svc]) or r.get("value", [None, "0"])[1] == "1"
        return out

    def alert_firing(self, alert: str, labels: dict[str, str] | None = None) -> bool:
        """Aktivní alert s názvem `alert`, jehož labely obsahují všechny `labels` (filtr na straně klienta)."""
        alerts = self._get(
            f"{self.cfg.alertmanager_url}/api/v2/alerts",
            {"filter": f'alertname="{alert}"', "active": "true", "silenced": "false", "inhibited": "false"},
        )
        want = labels or {}
        return any(
            (a.get("status") or {}).get("state") == "active"
            and all((a.get("labels") or {}).get(k) == v for k, v in want.items())
            for a in alerts
        )


DURATION = re.compile(r"^(\d+)(s|m)$")


def duration_s(value: str) -> int:
    m = DURATION.match(str(value))
    if not m:
        raise ValueError(f"neplatné trvání {value!r} (např. 30s, 3m)")
    return int(m.group(1)) * (60 if m.group(2) == "m" else 1)


def validate_scenarios(items: list[dict[str, Any]], cfg: Config | None = None) -> list[dict[str, Any]]:
    """Kompatibilita: tvar scénářů bez clusteru, viz `scenario.validate_scenarios`."""
    from .scenario import validate_scenarios as _validate

    return _validate(items, cfg)
