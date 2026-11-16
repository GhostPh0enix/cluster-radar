"""Pure aggregation of Hubble flows into compact groups."""

import re

FLOW_KEYS = ("src", "dst", "dst_port", "verdict", "drop_reason")
DROP_KEYS = ("src", "dst", "dst_port", "drop_reason")


def endpoint_name(flow: dict, side: str) -> str:
    """`ns/pod`, else a reserved label (e.g. reserved:world), else the IP."""
    ep = flow.get(side) or {}
    if ep.get("pod_name"):
        return f"{ep.get('namespace', '')}/{ep['pod_name']}"
    for label in ep.get("labels") or []:
        if isinstance(label, str) and label.startswith("reserved:"):
            return label
    return (flow.get("IP") or {}).get(side) or "unknown"


def dst_port(flow: dict) -> int | None:
    for proto in (flow.get("l4") or {}).values():
        if isinstance(proto, dict) and "destination_port" in proto:
            return proto["destination_port"]
    return None


def _seconds(ts: str) -> str:
    return re.sub(r"\.\d+", "", ts)


def aggregate(flows: list[dict], keys: tuple[str, ...] = FLOW_KEYS) -> dict:
    """Group flows by `keys`; groups sorted by count desc, then last_seen desc."""
    groups: dict[tuple, dict] = {}
    for f in flows:
        verdict = f.get("verdict")
        row = {
            "src": endpoint_name(f, "source"),
            "dst": endpoint_name(f, "destination"),
            "dst_port": dst_port(f),
            "verdict": verdict,
            "drop_reason": f.get("drop_reason_desc") if verdict == "DROPPED" else None,
        }
        g = groups.setdefault(tuple(row[k] for k in keys), {**row, "count": 0, "last_seen": ""})
        g["count"] += 1
        g["last_seen"] = max(g["last_seen"], _seconds(f.get("time") or ""))
    out = sorted(groups.values(), key=lambda g: (-g["count"], _neg(g["last_seen"])))
    for g in out:
        g["last_seen"] = g["last_seen"] or None
    return {"total_flows": len(flows), "groups": out}


def _neg(s: str) -> tuple:
    return tuple(-ord(c) for c in s)
