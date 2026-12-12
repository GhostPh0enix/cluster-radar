"""Input validation for the HTTP API and MCP tools (spec 21). Raises ValueError with a Czech message."""

import re

NS_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
# RFC 1123 label: letters, digits, hyphen inside, 1–63 chars.
LABEL_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
MAX_HOSTS = 1000


def namespace(value) -> str | None:
    if value is not None and (not isinstance(value, str) or not NS_RE.match(value)):
        raise ValueError("namespace musí být null nebo platné jméno namespace")
    return value


def host(value, wildcard: bool = False) -> str:
    """DNS name (RFC 1123, max 253 chars), lowercased, without the trailing dot.
    `wildcard=True` also accepts `*.example.cz` (Ingress/Gateway hosts can be wildcards)."""
    if not isinstance(value, str):
        raise ValueError("host musí být řetězec (DNS jméno)")
    h = value.strip().lower()
    h = h[:-1] if h.endswith(".") else h
    labels = h.split(".")
    if wildcard and len(labels) > 1 and labels[0] == "*":
        labels = labels[1:]
    if not h or len(h) > 253 or not all(LABEL_RE.match(lb) for lb in labels):
        raise ValueError(f"host {value[:100]!r} není platné DNS jméno (RFC 1123, max 253 znaků)")
    return h


def port(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError("port musí být celé číslo 1–65535")
    return value


def hosts(value) -> list[str] | None:
    """None = no filter. A list filters run targets to these hosts (wildcard hosts allowed)."""
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("hosts musí být null nebo seznam DNS jmen")
    if len(value) > MAX_HOSTS:
        raise ValueError(f"hosts může mít nejvýš {MAX_HOSTS} položek")
    return list(dict.fromkeys(host(h, wildcard=True) for h in value))
