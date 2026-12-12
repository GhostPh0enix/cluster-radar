"""Spec 61: scénář v2, validace (každé pravidlo z Bezpečnosti), NodeFailure, úklid, inline běh, více služeb."""

import time

import httpx
import pytest
from starlette.testclient import TestClient

from chaos_check.api import Service, create_app
from chaos_check.clients import CORDON_ANNOTATION, ClientError, HttpMonitoring
from chaos_check.runner import Run
from chaos_check.scenario import ScenarioError, load_catalog, normalize, resolve
from fakes import CFG, K1, Clock, FakeCluster, FakeMonitoring

D1 = {"id": "D1", "title": "Výpadek storefront", "kind": "PodChaos", "duration": "2m",
      "target": {"namespace": "shop", "services": ["storefront"]}, "spec": {"action": "pod-failure"},
      "expected_alert": "PrazirnaServiceDown", "expected_alert_labels": {"namespace": "shop", "service": "storefront"},
      "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "pass", "source": "builtin"}
D2 = {"id": "D2", "title": "Výpadek workeru", "kind": "NodeFailure", "duration": "3m",
      "target": {"namespace": "orders", "services": ["orders-api", "order-worker"], "node": "auto"},
      "expected_alert": "PrazirnaServiceDown", "expected_alert_labels": {"namespace": "orders"},
      "expected_result": "pass"}
RULES = ("ClusterRadarChaosTargetDown", "PrazirnaServiceDown")


def scenario(base=D1, **changes):
    s = {**base, **changes}
    if "target" in changes:
        s["target"] = {**base.get("target", {}), **changes["target"]}
    return s


def check(raw, cluster=None, mon=None):
    """normalize + resolve, vrátí (warnings, plan) nebo vyhodí ScenarioError."""
    cluster = cluster or FakeCluster()
    s, warnings = normalize(raw, CFG, require_id=False)
    more, plan = resolve(s, CFG, cluster, mon or FakeMonitoring(Clock(), cluster, rules=RULES))
    return warnings + more, plan


def errors(raw, cluster=None):
    with pytest.raises(ScenarioError) as exc:
        check(raw, cluster)
    return " ".join(exc.value.errors)


def execute(raw, cluster=None, plan=None, sleep=None, **mon_kwargs):
    clock = Clock()
    cluster = cluster or FakeCluster()
    mon = FakeMonitoring(clock, cluster, rules=mon_kwargs.pop("rules", RULES), **mon_kwargs)
    state = Run(raw, CFG, cluster, mon, clock=clock, sleep=sleep or clock.sleep, plan=plan).execute()
    return state, cluster, mon


def checks(state):
    return {f["check"]: f["status"] for f in state["findings"]}


# ---------------------------------------------------------------------------- tvar a normalizace


def test_legacy_scenario_gets_target_from_config():
    s, _ = normalize(K1, CFG)
    assert s["target"] == {"namespace": "scn-chaos", "services": ["podinfo"], "node": None}
    assert s["source"] == "builtin" and s["expected_alert_labels"] == {}
    assert normalize(s, CFG)[0] == s  # idempotentní


def test_valid_d1_plan():
    warnings, plan = check(D1)
    assert warnings == []
    assert plan == {"kind": "PodChaos", "namespace": "shop",
                    "services": [{"name": "storefront", "selector": {"app": "storefront"}, "pods": 2}],
                    "pods": 2, "node": None, "duration_s": 120, "expected_alert": "PrazirnaServiceDown",
                    "rule_exists": True}


@pytest.mark.parametrize("duration,ok", [("29s", False), ("30s", True), ("5m", True), ("301s", False),
                                         ("6m", False), ("2h", False), ("", False)])
def test_duration_range(duration, ok):
    if ok:
        check(scenario(duration=duration))
    else:
        msg = errors(scenario(duration=duration))
        assert "30s–5m" in msg or "neplatné trvání" in msg


def test_at_most_five_services_and_at_least_one():
    six = ["a", "b", "c", "d", "e", "f"]
    assert "Nejvýš 5 služeb" in errors(scenario(target={"services": six}))
    assert "neprázdný seznam" in errors(scenario(target={"services": []}))
    assert "duplicity" in errors(scenario(target={"services": ["cart", "cart"]}))


def test_shape_errors_are_collected():
    msg = errors({"kind": "KernelChaos", "duration": "3h", "target": {"namespace": "Shop!", "services": ["x"]},
                  "expected_alert": "", "expected_result": "maybe", "source": "evil"})
    for part in ("nepodporovaný druh", "neplatné trvání", "target.namespace", "expected_alert", "expected_result", "source"):
        assert part in msg


def test_node_only_for_nodefailure_and_nodefailure_has_no_spec():
    assert "target.node patří jen" in errors(scenario(target={"node": "w1"}))
    assert "NodeFailure nemá spec" in errors(scenario(D2, spec={"action": "pod-failure"}))


def test_id_required_only_for_catalog():
    raw = {k: v for k, v in D1.items() if k != "id"}
    assert normalize(raw, CFG, require_id=False)[0]["id"] is None
    with pytest.raises(ScenarioError):
        normalize(raw, CFG)


# ---------------------------------------------------------------------------- namespace


def test_namespace_without_label_is_rejected():
    assert "nemá label cluster-radar/chaos=allowed" in errors(scenario(target={"namespace": "plain", "services": ["web"]}))


@pytest.mark.parametrize("ns", ["monitoring", "kube-system", "cluster-radar", "kagent", "argocd", "kube-public"])
def test_protected_namespaces_are_rejected_even_with_label(ns):
    # monitoring má ve falešném clusteru label allowed, přesto nesmí
    assert "chráněný" in errors(scenario(target={"namespace": ns, "services": ["prometheus"]}))


def test_chaos_namespace_allowed_without_label():
    warnings, plan = check(K1)
    assert plan["namespace"] == "scn-chaos" and plan["pods"] == 1


def test_missing_namespace():
    assert "neexistuje" in errors(scenario(target={"namespace": "nowhere", "services": ["x"]}))


def test_namespace_without_inject_annotation_warns():
    cluster = FakeCluster()
    next(n for n in cluster.ns if n["name"] == "shop")["annotations"] = {}
    warnings, _ = check(D1, cluster)
    assert any("chaos-mesh.org/inject" in w for w in warnings)


# ---------------------------------------------------------------------------- služby a pody


def test_service_must_exist():
    assert "Služba shop/nope neexistuje" in errors(scenario(target={"services": ["storefront", "nope"]}))


def test_service_without_selector_is_rejected():
    assert "nemá selector" in errors(scenario(target={"services": ["headless"]}))


def test_at_most_twenty_pods():
    pods = [{"name": f"cart-{i}", "namespace": "shop", "labels": {"app": "cart"}, "node": "w1"} for i in range(21)]
    assert "21 podů" in errors(scenario(target={"services": ["cart"]}), FakeCluster(pods=pods))
    check(scenario(target={"services": ["cart"]}), FakeCluster(pods=pods[:20]))


def test_service_without_pods_warns():
    warnings, plan = check(scenario(target={"services": ["cart"]}), FakeCluster(pods=[]))
    assert plan["pods"] == 0 and any("žádný běžící pod" in w for w in warnings)


def test_missing_rule_is_warning_not_error():
    cluster = FakeCluster()
    warnings, plan = check(D1, cluster, FakeMonitoring(Clock(), cluster, rules=()))
    assert plan["rule_exists"] is False and any("PrazirnaServiceDown v Prometheu neexistuje" in w for w in warnings)


# ---------------------------------------------------------------------------- NodeFailure validace


def test_nodefailure_auto_picks_worker_with_most_target_pods():
    warnings, plan = check(D2)
    # orders-api 2× na w2, order-worker na w3 -> w2
    assert plan["node"] == "w2" and plan["node_auto"] is True
    assert plan["namespaces"] == ["orders", "scn-chaos", "shop"]
    assert plan["node_pods"] == 4  # storefront-2, cart-1, orders-api-1, orders-api-2 (ne plain, ne kube-system)
    assert [s["pods_on_node"] for s in plan["services"]] == [2, 0]


def test_nodefailure_rejects_control_plane():
    assert "control-plane" in errors(scenario(D2, target={"node": "cp1"}))


def test_nodefailure_rejects_not_ready_worker():
    cluster = FakeCluster()
    cluster.node("w3")["ready"] = False
    assert "není Ready" in errors(scenario(D2, target={"node": "w3"}), cluster)


def test_nodefailure_needs_two_schedulable_workers_left():
    cluster = FakeCluster()
    cluster.node("w3")["unschedulable"] = True
    assert "zůstalo 1 schedulable" in errors(scenario(D2, target={"node": "w2"}), cluster)
    assert "Žádný worker nejde vyřadit" in errors(D2, cluster)


def test_nodefailure_rejects_cordoned_or_missing_node():
    cluster = FakeCluster(nodes=[*FakeCluster().nodes, {"name": "w4", "labels": {}, "annotations": {}, "ready": True,
                                                         "unschedulable": True}])
    assert "už je vyřazený" in errors(scenario(D2, target={"node": "w4"}), cluster)
    assert "Node w9 neexistuje" in errors(scenario(D2, target={"node": "w9"}))


def test_nodefailure_auto_skips_ineligible_nodes():
    cluster = FakeCluster(nodes=[*FakeCluster().nodes, {"name": "w4", "labels": {}, "annotations": {}, "ready": True,
                                                         "unschedulable": False}])
    cluster.node("w2")["ready"] = False   # nejvíc podů, ale není Ready
    _, plan = check(D2, cluster)
    assert plan["node"] == "w3"


# ---------------------------------------------------------------------------- běh: více služeb


def test_multi_service_podchaos_per_service_in_target_namespace():
    s = scenario(target={"services": ["storefront", "cart"]})
    state, cluster, mon = execute(s)
    assert state["result"] == "pass", state
    assert [(k, spec["selector"]) for k, _, spec in cluster.created] == [
        ("PodChaos", {"namespaces": ["shop"], "labelSelectors": {"app": "storefront"}}),
        ("PodChaos", {"namespaces": ["shop"], "labelSelectors": {"app": "cart"}})]
    assert all(spec["duration"] == "2m" and spec["mode"] == "all" for _, _, spec in cluster.created)
    assert set(cluster.created_ns.values()) == {"shop"}
    assert sorted(n for _, n in cluster.deleted) == sorted(n for _, n, _ in cluster.created)
    assert set(mon.up_queries) == {("shop", ("storefront", "cart"))}
    assert {(a, tuple(sorted(labels.items()))) for a, labels in mon.alert_queries} == {
        ("PrazirnaServiceDown", (("namespace", "shop"), ("service", "storefront")))}
    target = state["findings"][0]["target"]
    assert target == {"kind": "Service", "namespace": "shop", "name": "storefront, cart"}
    assert state["scenario"]["target"]["namespace"] == "shop" and state["plan"]["pods"] == 3


def test_multi_service_networkpolicy_uses_service_selectors():
    s = scenario(kind="NetworkPolicy", target={"services": ["storefront", "cart"]},
                 spec={"policyTypes": ["Ingress"], "ingress": [], "podSelector": {"matchLabels": {"x": "y"}}})
    state, cluster, _ = execute(s)
    assert [spec["podSelector"] for _, _, spec in cluster.created] == [
        {"matchLabels": {"app": "storefront"}}, {"matchLabels": {"app": "cart"}}]
    assert all("selector" not in spec and "duration" not in spec for _, _, spec in cluster.created)
    assert state["result"] == "pass"


def test_second_object_failure_cleans_up_first():
    cluster = FakeCluster()
    calls = []
    orig = cluster.create_chaos

    def create(kind, name, spec, namespace):
        calls.append(name)
        if len(calls) == 2:
            raise ClientError("druhý nejde")
        orig(kind, name, spec, namespace)

    cluster.create_chaos = create
    state, cluster, _ = execute(scenario(target={"services": ["storefront", "cart"]}), cluster)
    assert state["status"] == "error" and cluster.deleted == [("PodChaos", calls[0])]


# ---------------------------------------------------------------------------- běh: NodeFailure


def test_nodefailure_happy_path():
    state, cluster, mon = execute(D2)
    assert state["status"] == "done" and state["result"] == "pass", state
    assert cluster.cordoned == ["w2"] and cluster.uncordoned == ["w2"]
    node = cluster.node("w2")
    assert node["unschedulable"] is False and CORDON_ANNOTATION not in node["annotations"]
    [(kind, name, spec)] = cluster.created
    assert kind == "PodChaos" and cluster.created_ns[name] == "orders"
    assert spec == {"action": "pod-failure", "mode": "all", "duration": "3m",
                    "selector": {"nodes": ["w2"], "namespaces": ["orders", "scn-chaos", "shop"]}}
    assert cluster.deleted == [("PodChaos", name)]
    events = [e["event"] for e in state["timeline"]]
    assert events.index("node_cordoned") < events.index("chaos_started") < events.index("chaos_ended") \
        < events.index("node_uncordoned") < events.index("service_recovered")
    assert set(mon.up_queries) == {("orders", ("orders-api", "order-worker"))}
    assert checks(state)["service_recovered"] == "pass"


def test_nodefailure_cleanup_when_chaos_creation_fails():
    state, cluster, _ = execute(D2, FakeCluster(fail_create_kind="PodChaos"))
    assert state["status"] == "error" and "nejde vytvořit" in state["error"]
    assert cluster.cordoned == ["w2"] and cluster.uncordoned == ["w2"]
    assert cluster.node("w2")["unschedulable"] is False


def test_nodefailure_cleanup_after_unexpected_error():
    cluster = FakeCluster()

    def boom(_):
        raise ZeroDivisionError

    state, cluster, _ = execute(D2, cluster, sleep=boom)
    assert state["status"] == "error"
    assert cluster.deleted and cluster.uncordoned == ["w2"]
    assert not cluster.node("w2")["unschedulable"]


def test_nodefailure_does_not_uncordon_node_taken_over():
    """Někdo mezitím node převzal (jiná anotace): úklid na něj nesáhne."""
    cluster = FakeCluster()
    orig = cluster.create_chaos

    def create(kind, name, spec, namespace):
        cluster.node("w2")["annotations"][CORDON_ANNOTATION] = "admin"
        orig(kind, name, spec, namespace)
        raise ClientError("chyba")

    cluster.create_chaos = create
    state, cluster, _ = execute(D2, cluster)
    assert cluster.uncordoned == [] and cluster.node("w2")["unschedulable"] is True
    assert any(e["event"] == "uncordon_skipped" for e in state["timeline"])


def test_nodefailure_rechecks_node_before_cordon():
    cluster = FakeCluster()
    _, plan = check(D2, cluster)
    cluster.node("w3")["ready"] = False  # mezi validací a během vypadl jiný worker
    state, cluster, _ = execute(normalize(D2, CFG)[0], cluster, plan=plan)
    assert state["status"] == "error" and "zůstalo 1" in state["error"]
    assert cluster.cordoned == [] and cluster.created == []


def test_uncordon_failure_is_reported():
    state, cluster, _ = execute(D2, FakeCluster(fail_uncordon=True))
    assert state["status"] == "error"
    assert any(e["event"] == "cleanup_failed" and "w2" in e["detail"] for e in state["timeline"])


# ---------------------------------------------------------------------------- úklid při startu


def test_startup_reconcile_uncordons_orphaned_nodes_only():
    cluster = FakeCluster()
    cluster.cordon_node("w1", "old-run")          # běh, který přerušil restart
    cluster.node("w3")["unschedulable"] = True    # ručně cordon, bez naší anotace
    service = Service(CFG, cluster, FakeMonitoring(Clock(), cluster))
    assert service.reconcile() == ["w1"]
    assert cluster.node("w1")["unschedulable"] is False and CORDON_ANNOTATION not in cluster.node("w1")["annotations"]
    assert cluster.node("w3")["unschedulable"] is True


def test_reconcile_keeps_node_of_active_run():
    cluster = FakeCluster()
    service = Service(CFG, cluster, FakeMonitoring(Clock(), cluster))

    class Alive:
        def is_alive(self):
            return True

    service._active, service._thread = "run-1", Alive()
    cluster.cordon_node("w1", "run-1")
    cluster.cordon_node("w2", "run-0")
    assert service.reconcile() == ["w2"]
    assert cluster.node("w1")["unschedulable"] is True


# ---------------------------------------------------------------------------- katalog


def test_catalog_merges_labeled_configmaps_in_allowed_namespaces():
    d3 = scenario(id="D3", kind="StressChaos", target={"services": ["orders-api"], "namespace": "orders"},
                  spec={"stressors": {"cpu": {"workers": 2, "load": 100}}}, expected_alert="PrazirnaCpuSaturated",
                  expected_result="fail")
    cluster = FakeCluster(extra_cms={
        "shop": [("prazirna-chaos-scenarios", [D1, D2, d3, {**D1, "id": "K1"}, {"id": "BAD", "kind": "X"}])],
        "plain": [("evil", [{**D1, "id": "E1"}])],             # namespace bez labelu: ignoruje se
        "monitoring": [("evil", [{**D1, "id": "E2"}])],        # chráněný namespace: ignoruje se
    })
    ids = [s["id"] for s in load_catalog(CFG, cluster)]
    assert ids == ["K1", "K4", "D1", "D2", "D3"]


# ---------------------------------------------------------------------------- HTTP API


def make_client(cluster=None, rules=RULES):
    cluster = cluster or FakeCluster()
    clock = Clock()
    mon = FakeMonitoring(clock, cluster, rules=rules)

    def factory(s, cfg, c, m, plan=None):
        return Run(s, cfg, c, m, clock=clock, sleep=clock.sleep, plan=plan)

    service = Service(CFG, cluster, mon, run_factory=factory)
    return TestClient(create_app(service)), service, cluster


def wait_done(client, run_id):
    for _ in range(200):
        state = client.get(f"/api/v1/runs/{run_id}").json()
        if state["status"] != "running":
            return state
        time.sleep(0.01)
    raise AssertionError("běh neskončil")


def test_api_validate_ok_and_422():
    client, _, _ = make_client()
    r = client.post("/api/v1/validate", json={"scenario": {k: v for k, v in D2.items() if k != "id"}})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"scenario", "warnings", "plan"}
    assert body["scenario"]["id"] is None and body["scenario"]["source"] == "user"
    assert body["plan"]["node"] == "w2" and body["plan"]["rule_exists"] is True
    bad = client.post("/api/v1/validate", json={"scenario": scenario(target={"namespace": "kube-system"})})
    assert bad.status_code == 422 and "chráněný" in bad.json()["errors"][0]
    assert client.post("/api/v1/validate", json={"scenario": "D1"}).status_code == 422


def test_api_nodes():
    client, _, cluster = make_client()
    cluster.cordon_node("w3", "x")
    assert client.get("/api/v1/nodes").json() == [
        {"name": "w1", "ready": True, "schedulable": True, "pods_in_allowed": 2, "eligible": False, "cordoned_by": None},
        {"name": "w2", "ready": True, "schedulable": True, "pods_in_allowed": 4, "eligible": False, "cordoned_by": None},
        {"name": "w3", "ready": True, "schedulable": False, "pods_in_allowed": 1, "eligible": False, "cordoned_by": "x"},
    ]
    cluster.uncordon_node("w3")
    assert all(n["eligible"] for n in client.get("/api/v1/nodes").json())


def test_api_inline_run():
    client, _, cluster = make_client()
    inline = {k: v for k, v in D1.items() if k != "id"} | {"source": "agent"}
    r = client.post("/api/v1/run", json={"scenario": inline})
    assert r.status_code == 202
    state = wait_done(client, r.json()["run_id"])
    assert state["status"] == "done" and state["result"] == "pass"
    assert state["scenario"]["id"] == "inline" and state["scenario"]["source"] == "agent"
    assert cluster.created[0][1].startswith("cr-inline-") and cluster.created_ns[cluster.created[0][1]] == "shop"


def test_api_run_rejects_invalid_inline_and_runs_catalog_v2():
    client, _, cluster = make_client(FakeCluster(extra_cms={"shop": [("prazirna", [D2])]}))
    r = client.post("/api/v1/run", json={"scenario": scenario(target={"namespace": "plain", "services": ["web"]})})
    assert r.status_code == 422 and r.json()["errors"]
    assert cluster.created == []
    r = client.post("/api/v1/run", json={"scenario": "D2"})
    assert r.status_code == 202
    state = wait_done(client, r.json()["run_id"])
    assert state["result"] == "pass" and cluster.uncordoned == ["w2"]


def test_api_run_uncordons_orphan_before_new_run():
    client, _, cluster = make_client()
    cluster.cordon_node("w1", "crashed-run")
    r = client.post("/api/v1/run", json={"scenario": "K1"})
    assert r.status_code == 202
    wait_done(client, r.json()["run_id"])
    assert cluster.uncordoned[0] == "w1"


# ---------------------------------------------------------------------------- monitoring (HTTP)


def test_http_monitoring_targets_and_alert_label_filter():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/query":
            assert request.url.params["query"] == 'up{namespace="orders",service=~"orders-api|order-worker|gone"}'
            return httpx.Response(200, json={"data": {"result": [
                {"metric": {"service": "orders-api"}, "value": [0, "1"]},
                {"metric": {"service": "orders-api"}, "value": [0, "0"]},
                {"metric": {"service": "order-worker"}, "value": [0, "0"]}]}})
        return httpx.Response(200, json=[
            {"labels": {"alertname": "PrazirnaServiceDown", "namespace": "shop", "service": "cart"},
             "status": {"state": "active"}}])

    mon = HttpMonitoring(CFG, http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert mon.target_up("orders", ["orders-api", "order-worker", "gone"]) == {
        "orders-api": True, "order-worker": False, "gone": None}
    assert mon.alert_firing("PrazirnaServiceDown") is True
    assert mon.alert_firing("PrazirnaServiceDown", {"namespace": "shop"}) is True
    assert mon.alert_firing("PrazirnaServiceDown", {"namespace": "shop", "service": "storefront"}) is False
