"""Adaptéry: Kubernetes (ConfigMap se scénáři, Chaos Mesh objekty), Prometheus, Alertmanager.

Do clusteru zapisuje jen `create_chaos` / `delete_chaos`, a to jen v namespace z konfigurace (Role v chartu).
"""

from __future__ import annotations

import re
from typing import Any, Protocol

import httpx
import yaml

from .config import Config

CHAOS_GROUP = "chaos-mesh.org"
CHAOS_VERSION = "v1alpha1"
PLURALS = {"PodChaos": "podchaos", "NetworkChaos": "networkchaos", "StressChaos": "stresschaos", "HTTPChaos": "httpchaos"}
# Porucha bez Chaos Mesh: běžný Kubernetes objekt (NetworkPolicy vynucuje Cilium). Na Talosu NetworkChaos
# nefunguje (Chaos Mesh potřebuje legacy iptables, Talos má jen nftables).
NATIVE = {"NetworkPolicy"}
KINDS = set(PLURALS) | NATIVE


class ClientError(RuntimeError):
    """Chyba volání. Zpráva je pro uživatele (česky)."""


class Cluster(Protocol):
    def load_scenarios(self) -> list[dict[str, Any]]: ...
    def create_chaos(self, kind: str, name: str, spec: dict[str, Any]) -> None: ...
    def delete_chaos(self, kind: str, name: str) -> None: ...
    def chaos_status(self, kind: str, name: str) -> dict[str, Any]: ...
    def force_remove_finalizers(self, kind: str, name: str) -> None: ...


class Monitoring(Protocol):
    def rule_exists(self, alert: str) -> bool: ...
    def target_up(self) -> bool | None: ...
    def alert_firing(self, alert: str) -> bool: ...


class KubeCluster:
    def __init__(self, cfg: Config):
        from kubernetes import client, config

        try:
            config.load_incluster_config()
        except config.ConfigException:
            config.load_kube_config()
        self.cfg = cfg
        self.core = client.CoreV1Api()
        self.custom = client.CustomObjectsApi()
        self.net = client.NetworkingV1Api()
        self._api_exc = client.ApiException

    def load_scenarios(self) -> list[dict[str, Any]]:
        try:
            cm = self.core.read_namespaced_config_map(self.cfg.scenarios_configmap, self.cfg.namespace)
        except self._api_exc as exc:
            raise ClientError(f"ConfigMap se scénáři nejde načíst (HTTP {exc.status}).") from None
        data = yaml.safe_load((cm.data or {}).get("scenarios.yaml") or "") or {}
        return validate_scenarios(data.get("scenarios") or [])

    def create_chaos(self, kind: str, name: str, spec: dict[str, Any]) -> None:
        labels = {"cluster-radar/chaos-check": "true"}
        if kind == "NetworkPolicy":
            np = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
                  "metadata": {"name": name, "namespace": self.cfg.namespace, "labels": labels}, "spec": spec}
            try:
                self.net.create_namespaced_network_policy(self.cfg.namespace, np)
            except self._api_exc as exc:
                raise ClientError(f"NetworkPolicy nejde vytvořit (HTTP {exc.status}).") from None
            return
        body = {
            "apiVersion": f"{CHAOS_GROUP}/{CHAOS_VERSION}",
            "kind": kind,
            "metadata": {"name": name, "namespace": self.cfg.namespace, "labels": {"cluster-radar/chaos-check": "true"}},
            "spec": spec,
        }
        try:
            self.custom.create_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, self.cfg.namespace, PLURALS[kind], body)
        except self._api_exc as exc:
            raise ClientError(f"Poruchu {kind} nejde vytvořit (HTTP {exc.status}): {str(exc.body)[:300]}") from None

    def delete_chaos(self, kind: str, name: str) -> None:
        try:
            if kind == "NetworkPolicy":
                self.net.delete_namespaced_network_policy(name, self.cfg.namespace)
            else:
                self.custom.delete_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, self.cfg.namespace, PLURALS[kind], name)
        except self._api_exc as exc:
            if exc.status != 404:
                raise ClientError(f"Poruchu {kind}/{name} nejde smazat (HTTP {exc.status}).") from None

    def chaos_status(self, kind: str, name: str) -> dict[str, Any]:
        """exists, injected (porucha opravdu působí) a poslední zpráva Chaos Mesh."""
        try:
            if kind == "NetworkPolicy":
                self.net.read_namespaced_network_policy(name, self.cfg.namespace)
                return {"exists": True, "injected": True, "message": ""}
            obj = self.custom.get_namespaced_custom_object(CHAOS_GROUP, CHAOS_VERSION, self.cfg.namespace, PLURALS[kind], name)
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

    def force_remove_finalizers(self, kind: str, name: str) -> None:
        """Jen pro poruchu, která se nikdy neprojevila: Chaos Mesh ji jinak nepustí (finalizer čeká na obnovu)."""
        if kind in NATIVE:
            return
        try:
            self.custom.patch_namespaced_custom_object(
                CHAOS_GROUP, CHAOS_VERSION, self.cfg.namespace, PLURALS[kind], name, {"metadata": {"finalizers": []}})
        except self._api_exc as exc:
            if exc.status != 404:
                raise ClientError(f"Finalizer poruchy {kind}/{name} nejde odebrat (HTTP {exc.status}).") from None


class HttpMonitoring:
    def __init__(self, cfg: Config, timeout: float = 10.0):
        self.cfg = cfg
        self.http = httpx.Client(timeout=timeout)

    def _get(self, url: str, params: dict[str, str] | None = None) -> Any:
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

    def target_up(self) -> bool | None:
        """True = up, False = down, None = target chybí."""
        q = f'up{{namespace="{self.cfg.namespace}",service="{self.cfg.service}"}}'
        result = self._get(f"{self.cfg.prometheus_url}/api/v1/query", {"query": q}).get("data", {}).get("result", [])
        if not result:
            return None
        return any(r.get("value", [None, "0"])[1] == "1" for r in result)

    def alert_firing(self, alert: str) -> bool:
        alerts = self._get(
            f"{self.cfg.alertmanager_url}/api/v2/alerts",
            {"filter": f'alertname="{alert}"', "active": "true", "silenced": "false", "inhibited": "false"},
        )
        return any((a.get("status") or {}).get("state") == "active" for a in alerts)


DURATION = re.compile(r"^(\d+)(s|m)$")


def duration_s(value: str) -> int:
    m = DURATION.match(str(value))
    if not m:
        raise ValueError(f"neplatné trvání {value!r} (např. 30s, 3m)")
    return int(m.group(1)) * (60 if m.group(2) == "m" else 1)


def validate_scenarios(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for s in items:
        if s.get("kind") not in KINDS:
            raise ClientError(f"Scénář {s.get('id')}: nepodporovaný druh poruchy {s.get('kind')!r}.")
        if not s.get("id") or not s.get("expected_alert"):
            raise ClientError("Scénář bez id nebo expected_alert.")
        try:
            duration_s(s.get("duration", ""))
        except ValueError as exc:
            raise ClientError(f"Scénář {s['id']}: {exc}") from None
        out.append(s)
    return out
