import json

from conftest import flow_line
from hubble_mcp.aggregate import DROP_KEYS, aggregate, endpoint_name
from hubble_mcp.hubble import parse_flows


def flows(*lines):
    return parse_flows("\n".join(lines))


def test_groups_and_counts():
    fl = flows(
        flow_line(time="2026-11-23T10:00:00.1Z"),
        flow_line(time="2026-11-23T10:00:09.9Z"),
        flow_line(verdict="DROPPED", reason="POLICY_DENIED", time="2026-11-23T10:00:05Z"),
    )
    out = aggregate(fl)
    assert out["total_flows"] == 3
    assert out["groups"][0] == {
        "src": "demo/frontend-1", "dst": "demo/backend-1", "dst_port": 8080,
        "verdict": "FORWARDED", "drop_reason": None, "count": 2,
        "last_seen": "2026-11-23T10:00:09Z",
    }
    assert out["groups"][1]["verdict"] == "DROPPED"
    assert out["groups"][1]["drop_reason"] == "POLICY_DENIED"


def test_drops_ignore_verdict_key():
    fl = flows(*[flow_line(verdict="DROPPED", reason="POLICY_DENIED") for _ in range(3)])
    out = aggregate(fl, DROP_KEYS)
    assert len(out["groups"]) == 1 and out["groups"][0]["count"] == 3


def test_different_reason_ports_split():
    fl = flows(
        flow_line(verdict="DROPPED", reason="POLICY_DENIED"),
        flow_line(verdict="DROPPED", reason="CT_MAP_INSERTION_FAILED"),
        flow_line(verdict="DROPPED", reason="POLICY_DENIED", port=9090),
    )
    assert len(aggregate(fl, DROP_KEYS)["groups"]) == 3


def test_empty():
    assert aggregate([]) == {"total_flows": 0, "groups": []}


def test_parse_skips_non_flow_and_blank_lines():
    out = parse_flows('\n{"node_status":{"state_change":"NODE_CONNECTED"}}\n{"lost_events":{}}\n' + flow_line() + "\n")
    assert len(out) == 1


def test_parse_bad_json():
    import pytest
    from hubble_mcp.hubble import HubbleError
    with pytest.raises(HubbleError):
        parse_flows("not json")


def test_endpoint_fallbacks():
    world = {"source": {"labels": ["reserved:world"]}, "IP": {"source": "1.2.3.4"}}
    assert endpoint_name(world, "source") == "reserved:world"
    ip_only = {"destination": {}, "IP": {"destination": "10.1.1.1"}}
    assert endpoint_name(ip_only, "destination") == "10.1.1.1"
    assert endpoint_name({}, "source") == "unknown"


def test_no_l4_and_udp_port():
    f = json.loads(flow_line(extra={"l4": {"UDP": {"destination_port": 53}}}))["flow"]
    assert aggregate([f])["groups"][0]["dst_port"] == 53
    f.pop("l4")
    assert aggregate([f])["groups"][0]["dst_port"] is None
