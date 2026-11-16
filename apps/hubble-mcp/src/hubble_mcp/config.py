"""Environment-based configuration."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    relay: str = "hubble-relay.kube-system.svc:80"
    hubble_bin: str = "hubble"
    timeout_s: int = 20
    port: int = 8080

    @classmethod
    def from_env(cls, env=None) -> "Config":
        env = os.environ if env is None else env
        d = cls()
        return cls(
            relay=env.get("HUBBLE_RELAY") or d.relay,
            hubble_bin=env.get("HUBBLE_BIN") or d.hubble_bin,
            timeout_s=int(env.get("HUBBLE_TIMEOUT_S") or d.timeout_s),
            port=int(env.get("PORT") or d.port),
        )
