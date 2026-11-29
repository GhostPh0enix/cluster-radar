"""Environment-based configuration (spec 02: env vars only, defaults in README)."""

import os
from dataclasses import dataclass

DEFAULT_PROMETHEUS_URL = "http://kps-kube-prometheus-stack-prometheus.monitoring:9090"
DEFAULT_PROMETHEUS_CR = "monitoring/kps-kube-prometheus-stack-prometheus"


@dataclass(frozen=True)
class Config:
    prometheus_url: str = DEFAULT_PROMETHEUS_URL
    prometheus_cr: str = DEFAULT_PROMETHEUS_CR  # "<namespace>/<name>"
    timeout_s: float = 10.0
    series_window: str = "10m"
    port: int = 8080

    @property
    def prometheus_cr_ref(self) -> tuple[str, str]:
        ns, _, name = self.prometheus_cr.partition("/")
        return ns, name

    @classmethod
    def from_env(cls, env=None) -> "Config":
        env = os.environ if env is None else env
        d = cls()
        cfg = cls(
            prometheus_url=(env.get("PROMETHEUS_URL") or d.prometheus_url).rstrip("/"),
            prometheus_cr=env.get("PROMETHEUS_CR") or d.prometheus_cr,
            timeout_s=float(env.get("SCRAPE_CHECK_TIMEOUT_S") or d.timeout_s),
            series_window=env.get("SCRAPE_CHECK_SERIES_WINDOW") or d.series_window,
            port=int(env.get("PORT") or d.port),
        )
        ns, name = cfg.prometheus_cr_ref
        if not ns or not name:
            raise ValueError(f"PROMETHEUS_CR must be <namespace>/<name>, got {cfg.prometheus_cr!r}")
        if cfg.timeout_s <= 0:
            raise ValueError("SCRAPE_CHECK_TIMEOUT_S must be > 0")
        return cfg
