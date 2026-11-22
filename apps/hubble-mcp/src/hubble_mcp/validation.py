"""Strict input validation. Every value reaching the CLI passes through here."""

import re

VERDICTS = ("FORWARDED", "DROPPED", "ERROR")
MAX_LIMIT = 5000

_NAMESPACE = re.compile(r"[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?")
_POD_PREFIX = re.compile(r"[a-z0-9][-a-z0-9.]{0,252}")
_SINCE = re.compile(r"(?:[1-9][0-9]{0,4}[smh]){1,3}")


def namespace(value: object, field: str = "namespace") -> str:
    if not isinstance(value, str) or not _NAMESPACE.fullmatch(value):
        raise ValueError(f"invalid {field}: must be a Kubernetes namespace name")
    return value


def pod_prefix(value: object, field: str = "pod") -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _POD_PREFIX.fullmatch(value):
        raise ValueError(f"invalid {field}: must be a pod name prefix (a-z, 0-9, '-', '.')")
    return value


def port(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError("invalid dst_port: must be an integer 1-65535")
    return value


def verdict(value: object) -> str | None:
    if value is None:
        return None
    if value not in VERDICTS:
        raise ValueError(f"invalid verdict: must be one of {', '.join(VERDICTS)}")
    return value


def since(value: object) -> str:
    if not isinstance(value, str) or not _SINCE.fullmatch(value):
        raise ValueError("invalid since: use a duration like 30s, 5m, 1h")
    return value


def limit(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_LIMIT:
        raise ValueError(f"invalid limit: must be an integer 1-{MAX_LIMIT}")
    return value
