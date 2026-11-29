"""Konfigurace z proměnných prostředí (spec 60, Rozhraní)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    prometheus_url: str
    alertmanager_url: str
    namespace: str           # jediný namespace, kde smí vzniknout porucha
    scenarios_configmap: str
    service: str             # testovací služba (Service a label app)
    poll_s: float
    port: int

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            prometheus_url=os.environ.get("PROMETHEUS_URL", "http://kps-kube-prometheus-stack-prometheus.monitoring:9090"),
            alertmanager_url=os.environ.get("ALERTMANAGER_URL", "http://kps-kube-prometheus-stack-alertmanager.monitoring:9093"),
            namespace=os.environ.get("CHAOS_NAMESPACE", "scn-chaos"),
            scenarios_configmap=os.environ.get("SCENARIOS_CONFIGMAP", "chaos-scenarios"),
            service=os.environ.get("CHAOS_SERVICE", "podinfo"),
            poll_s=float(os.environ.get("POLL_S", "10")),
            port=int(os.environ.get("PORT", "8080")),
        )
