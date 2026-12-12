"""Konfigurace z proměnných prostředí (hodnoty v deploy/chart/values.yaml, components.webBackend)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    cert_check_url: str
    cert_check_timeout_s: float
    a2a_url: str
    radar_a2a_url: str
    scrape_check_url: str
    chaos_check_url: str
    scrape_check_timeout_s: float
    agent_timeout_s: float
    agent_namespace: str
    agent_name: str
    db_path: Path
    static_dir: Path
    username: str | None
    password: str | None
    demo: bool
    port: int

    @classmethod
    def from_env(cls) -> "Settings":
        default_static = Path(__file__).resolve().parent / "static"
        return cls(
            cert_check_url=os.environ.get("CERT_CHECK_URL", "http://cert-check.cluster-radar.svc:8080"),
            cert_check_timeout_s=float(os.environ.get("CERT_CHECK_TIMEOUT_S", "60")),
            a2a_url=os.environ.get(
                "KAGENT_A2A_URL",
                "http://kagent-controller.kagent.svc:8083/api/a2a/kagent/scrape-investigator",
            ),
            # Agent radar (spec 42): chat na stránkách webu (spec 51).
            radar_a2a_url=os.environ.get(
                "KAGENT_RADAR_A2A_URL",
                "http://kagent-controller.kagent.svc:8083/api/a2a/kagent/radar",
            ),
            agent_timeout_s=float(os.environ.get("AGENT_TIMEOUT_S", "400")),
            scrape_check_url=os.environ.get("SCRAPE_CHECK_URL", "http://scrape-check.cluster-radar.svc:8080"),
            chaos_check_url=os.environ.get("CHAOS_CHECK_URL", "http://chaos-check.cluster-radar.svc:8080"),
            scrape_check_timeout_s=float(os.environ.get("SCRAPE_CHECK_TIMEOUT_S", "30")),
            agent_namespace=os.environ.get("AGENT_NAMESPACE", "kagent"),
            agent_name=os.environ.get("AGENT_NAME", "scrape-investigator"),
            db_path=Path(os.environ.get("DB_PATH", "./radar.db")),
            static_dir=Path(os.environ.get("STATIC_DIR", str(default_static))),
            username=os.environ.get("WEB_BASIC_AUTH_USERNAME") or None,
            password=os.environ.get("WEB_BASIC_AUTH_PASSWORD") or None,
            # Demo: cert-check a agent se nevolají, vrací se ukázková data (lokální vývoj UI).
            demo=_bool("RADAR_DEMO"),
            port=int(os.environ.get("PORT", "8080")),
        )
