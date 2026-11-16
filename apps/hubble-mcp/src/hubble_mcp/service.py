"""Tool logic: validate, build filters, call hubble, aggregate. Never raises."""

import logging
import time

from . import validation as v
from .aggregate import DROP_KEYS, FLOW_KEYS, aggregate
from .config import Config
from .hubble import HubbleError, run_observe

log = logging.getLogger("hubble_mcp")

DROPS_MAX_FLOWS = 5000


def _side(flag: str, ns: str, pod: str | None) -> list[str]:
    """Namespace filter, or `ns/pod-prefix` pod filter (prefix match in hubble)."""
    if pod:
        return [f"--{flag}-pod={ns}/{pod}"]
    return [f"--{flag}-namespace={ns}"]


def flows_filters(src_namespace, src_pod, dst_namespace, dst_pod, dst_port, verdict, since) -> list[str]:
    """Validated filter argv for hubble_flows."""
    filters = [
        *_side("from", v.namespace(src_namespace, "src_namespace"), v.pod_prefix(src_pod, "src_pod")),
        *_side("to", v.namespace(dst_namespace, "dst_namespace"), v.pod_prefix(dst_pod, "dst_pod")),
    ]
    if (p := v.port(dst_port)) is not None:
        filters.append(f"--to-port={p}")
    if (vd := v.verdict(verdict)) is not None:
        filters.append(f"--verdict={vd}")
    filters.append(f"--since={v.since(since)}")
    return filters


def drops_filters(namespace, since) -> list[str]:
    """Validated filter argv for hubble_drops (namespace as source or destination)."""
    return [
        f"--namespace={v.namespace(namespace)}",
        "--verdict=DROPPED",
        f"--since={v.since(since)}",
    ]


def _time_key(flow: dict) -> tuple[str, str]:
    """Sort key for RFC3339 `time`; fraction is padded since trailing zeros may be trimmed."""
    t = str(flow.get("time") or "").removesuffix("Z")
    head, _, frac = t.partition(".")
    return head, frac.ljust(9, "0")


def _run(cfg: Config, tool: str, plan, keys: tuple[str, ...]) -> dict:
    """`plan()` returns (filters, limit) or raises ValueError on bad input."""
    start = time.monotonic()
    try:
        filters, limit = plan()
        result = aggregate(sorted(run_observe(cfg, filters), key=_time_key)[-limit:], keys)
        error = None
    except (ValueError, HubbleError) as e:
        result, error = {"error": str(e)}, str(e)
    except Exception as e:  # tool contract: never raise
        result, error = {"error": f"internal error: {e}"}, repr(e)
    log.info(
        "tool call",
        extra={"fields": {
            "tool": tool,
            "ok": error is None,
            "error": error,
            "total_flows": result.get("total_flows"),
            "duration_ms": round((time.monotonic() - start) * 1000),
        }},
    )
    return result


def hubble_flows(
    cfg: Config,
    src_namespace,
    src_pod=None,
    dst_namespace=None,
    dst_pod=None,
    dst_port=None,
    verdict=None,
    since="5m",
    limit=500,
) -> dict:
    def plan():
        if dst_namespace is None:
            raise ValueError("dst_namespace is required")
        n = v.limit(limit)
        return flows_filters(src_namespace, src_pod, dst_namespace, dst_pod, dst_port, verdict, since), n

    return _run(cfg, "hubble_flows", plan, FLOW_KEYS)


def hubble_drops(cfg: Config, namespace, since="15m") -> dict:
    return _run(
        cfg, "hubble_drops", lambda: (drops_filters(namespace, since), DROPS_MAX_FLOWS), DROP_KEYS
    )
