"""Environment-based configuration (spec 02: env vars only)."""

import ipaddress
import os
from dataclasses import dataclass, field


def parse_resolve(value: str | None) -> dict[str, str]:
    """`host1=172.18.0.10,host2=172.18.0.11` -> {host: ip}. Raises ValueError on bad input."""
    out: dict[str, str] = {}
    for part in (value or "").split(","):
        part = part.strip()
        if not part:
            continue
        host, sep, ip = part.partition("=")
        host, ip = host.strip().lower().rstrip("."), ip.strip()
        if not sep or not host or not ip:
            raise ValueError(f"CERT_CHECK_RESOLVE: invalid entry {part!r}, expected host=ip")
        ipaddress.ip_address(ip)  # raises ValueError
        out[host] = ip
    return out


@dataclass(frozen=True)
class Config:
    resolve: dict[str, str] = field(default_factory=dict)
    timeout_s: float = 5.0
    concurrency: int = 10
    interval_s: int = 3600
    port: int = 8080
    # Port for CC4/CC5. Spec 20: always 443. Not an env var; tests override it.
    tls_port: int = 443
    # CC6: Prometheus s pravidly alertů. Prázdné = CC6 skip (lokálně, testy).
    prometheus_url: str | None = None

    @classmethod
    def from_env(cls, env=None) -> "Config":
        env = os.environ if env is None else env
        d = cls()
        cfg = cls(
            resolve=parse_resolve(env.get("CERT_CHECK_RESOLVE")),
            timeout_s=float(env.get("CERT_CHECK_TIMEOUT_S") or d.timeout_s),
            concurrency=int(env.get("CERT_CHECK_CONCURRENCY") or d.concurrency),
            interval_s=int(env.get("CERT_CHECK_INTERVAL_S") or d.interval_s),
            port=int(env.get("PORT") or d.port),
            prometheus_url=env.get("PROMETHEUS_URL") or None,
        )
        if cfg.timeout_s <= 0 or cfg.concurrency < 1 or cfg.interval_s < 0:
            raise ValueError("CERT_CHECK_TIMEOUT_S > 0, CERT_CHECK_CONCURRENCY >= 1, CERT_CHECK_INTERVAL_S >= 0")
        return cfg
