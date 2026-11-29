"""CC6 alert_present (spec 20): existuje alert na vypršení certifikátu a pokrývá host?

Proposal: kontrola certifikátů má ověřit i to, „že existuje alert na vypršení“. Jeden dotaz na pravidla
a jeden na metriku za celý běh (ne za každý cíl), výsledek se pak rozdá cílům.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

# Metriky expirace certifikátu, nad kterými může být alert: naše, x509-certificate-exporter,
# cert-manager, blackbox exporter.
OWN_METRIC = "clusterradar_cert_not_after_timestamp_seconds"
EXPIRY_METRICS = (
    OWN_METRIC,
    "x509_cert_not_after",
    "certmanager_certificate_expiration_timestamp_seconds",
    "probe_ssl_earliest_cert_expiry",
)


@dataclass
class AlertInfo:
    configured: bool                     # PROMETHEUS_URL je nastavené
    error: str | None = None             # dotaz na Prometheus selhal
    rules: list[dict] = field(default_factory=list)   # [{"name", "metric", "group"}]
    covered_hosts: set[str] = field(default_factory=set)  # hosty s daty v OWN_METRIC

    @property
    def own_rules(self) -> list[dict]:
        return [r for r in self.rules if r["metric"] == OWN_METRIC]

    @property
    def other_rules(self) -> list[dict]:
        return [r for r in self.rules if r["metric"] != OWN_METRIC]


def _get(url: str, timeout: float) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - URL z konfigurace
        return json.loads(resp.read().decode("utf-8"))


def collect(prometheus_url: str | None, timeout: float = 5.0, get=_get) -> AlertInfo:
    if not prometheus_url:
        return AlertInfo(configured=False)
    base = prometheus_url.rstrip("/")
    try:
        groups = get(f"{base}/api/v1/rules?type=alert", timeout).get("data", {}).get("groups", [])
        rules = []
        for g in groups:
            for r in g.get("rules", []):
                expr = r.get("query") or ""
                metric = next((m for m in EXPIRY_METRICS if m in expr), None)
                if metric and r.get("health", "ok") == "ok":
                    rules.append({"name": r.get("name"), "metric": metric, "group": g.get("name")})
        q = urllib.parse.quote(f"count by (host) ({OWN_METRIC})")
        series = get(f"{base}/api/v1/query?query={q}", timeout).get("data", {}).get("result", [])
        hosts = {s.get("metric", {}).get("host") for s in series} - {None}
        return AlertInfo(configured=True, rules=rules, covered_hosts=hosts)
    except Exception as e:  # noqa: BLE001 - Prometheus nedostupný: CC6 = error, běh pokračuje
        return AlertInfo(configured=True, error=f"{type(e).__name__}: {e}")
