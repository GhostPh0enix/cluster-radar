"""Falešný cluster, monitoring a čas pro testy chaos-check (bez clusteru)."""

from __future__ import annotations

import copy

from chaos_check.clients import CORDON_ANNOTATION, ClientError
from chaos_check.config import Config

CFG = Config("http://prom", "http://am", "scn-chaos", "chaos-scenarios", "podinfo", poll_s=10, port=8080)

K1 = {"id": "K1", "title": "Pád", "kind": "PodChaos", "duration": "3m", "spec": {"action": "pod-failure", "mode": "all"},
      "expected_alert": "ClusterRadarChaosTargetDown", "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "pass"}
K4 = {**K1, "id": "K4", "kind": "StressChaos", "spec": {"mode": "all"}, "expected_alert": "ClusterRadarChaosCpuSaturated",
      "expected_result": "fail"}

ALLOWED = {"cluster-radar/chaos": "allowed"}
INJECT = {"chaos-mesh.org/inject": "enabled"}
CP = {"node-role.kubernetes.io/control-plane": ""}

NAMESPACES = [
    {"name": "scn-chaos", "labels": {"cluster-radar/scenario": "true"}, "annotations": INJECT},
    {"name": "shop", "labels": ALLOWED, "annotations": INJECT},
    {"name": "orders", "labels": ALLOWED, "annotations": INJECT},
    {"name": "monitoring", "labels": ALLOWED, "annotations": {}},     # label omylem: přesto chráněný
    {"name": "kube-system", "labels": {}, "annotations": {}},
    {"name": "plain", "labels": {}, "annotations": INJECT},
]
SERVICES = {
    ("scn-chaos", "podinfo"): {"app": "podinfo"},
    ("shop", "storefront"): {"app": "storefront"},
    ("shop", "cart"): {"app": "cart"},
    ("shop", "headless"): {},
    ("orders", "orders-api"): {"app": "orders-api"},
    ("orders", "order-worker"): {"app": "order-worker"},
    ("plain", "web"): {"app": "web"},
    ("monitoring", "prometheus"): {"app": "prometheus"},
    ("kube-system", "coredns"): {"k8s-app": "kube-dns"},
}
PODS = [
    {"name": "podinfo-1", "namespace": "scn-chaos", "labels": {"app": "podinfo"}, "node": "w1"},
    {"name": "storefront-1", "namespace": "shop", "labels": {"app": "storefront"}, "node": "w1"},
    {"name": "storefront-2", "namespace": "shop", "labels": {"app": "storefront"}, "node": "w2"},
    {"name": "cart-1", "namespace": "shop", "labels": {"app": "cart"}, "node": "w2"},
    {"name": "orders-api-1", "namespace": "orders", "labels": {"app": "orders-api"}, "node": "w2"},
    {"name": "orders-api-2", "namespace": "orders", "labels": {"app": "orders-api"}, "node": "w2"},
    {"name": "order-worker-1", "namespace": "orders", "labels": {"app": "order-worker"}, "node": "w3"},
    {"name": "web-1", "namespace": "plain", "labels": {"app": "web"}, "node": "w2"},
    {"name": "coredns-1", "namespace": "kube-system", "labels": {"k8s-app": "kube-dns"}, "node": "w2"},
]
NODES = [
    {"name": "cp1", "labels": CP, "annotations": {}, "ready": True, "unschedulable": False},
    {"name": "w1", "labels": {}, "annotations": {}, "ready": True, "unschedulable": False},
    {"name": "w2", "labels": {}, "annotations": {}, "ready": True, "unschedulable": False},
    {"name": "w3", "labels": {}, "annotations": {}, "ready": True, "unschedulable": False},
]


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeCluster:
    def __init__(self, scenarios=(K1, K4), fail_create=False, inject_ok=True, sticky=False, *, namespaces=None,
                 services=None, pods=None, nodes=None, extra_cms=None, fail_create_kind=None, fail_uncordon=False):
        self.scenarios = list(scenarios)
        self.created, self.deleted, self.forced = [], [], []
        self.created_ns: dict[str, str] = {}
        self.fail_create, self.fail_create_kind = fail_create, fail_create_kind
        self.inject_ok, self.sticky = inject_ok, sticky
        self.ns = copy.deepcopy(NAMESPACES if namespaces is None else namespaces)
        self.services = dict(SERVICES if services is None else services)
        self.pods = copy.deepcopy(PODS if pods is None else pods)
        self.nodes = copy.deepcopy(NODES if nodes is None else nodes)
        self.extra_cms = extra_cms or {}          # namespace -> [(cm_name, [scenario, ...])]
        self.cordoned, self.uncordoned = [], []
        self.fail_uncordon = fail_uncordon

    # čtení
    def read_scenarios(self, namespace, name):
        assert (namespace, name) == ("scn-chaos", "chaos-scenarios")
        return copy.deepcopy(self.scenarios)

    def list_scenario_configmaps(self, namespace):
        return copy.deepcopy(self.extra_cms.get(namespace, []))

    def namespaces(self):
        return copy.deepcopy(self.ns)

    def get_service(self, namespace, name):
        sel = self.services.get((namespace, name))
        return None if sel is None else {"name": name, "selector": dict(sel)}

    def list_pods(self, namespace, selector=None, node=None):
        return [{"name": p["name"], "namespace": namespace, "node": p["node"]} for p in self.pods
                if p["namespace"] == namespace
                and all(p["labels"].get(k) == v for k, v in (selector or {}).items())
                and (node is None or p["node"] == node)]

    def list_nodes(self):
        return copy.deepcopy(self.nodes)

    def node(self, name):
        return next(n for n in self.nodes if n["name"] == name)

    # zápis
    def cordon_node(self, name, run_id):
        n = self.node(name)
        n["unschedulable"] = True
        n["annotations"][CORDON_ANNOTATION] = run_id
        self.cordoned.append(name)

    def uncordon_node(self, name):
        if self.fail_uncordon:
            raise ClientError("uncordon selhal")
        n = self.node(name)
        n["unschedulable"] = False
        n["annotations"].pop(CORDON_ANNOTATION, None)
        self.uncordoned.append(name)

    def create_chaos(self, kind, name, spec, namespace):
        if self.fail_create or kind == self.fail_create_kind:
            raise ClientError("nejde vytvořit")
        self.created.append((kind, name, spec))
        self.created_ns[name] = namespace

    def delete_chaos(self, kind, name, namespace):
        assert self.created_ns.get(name) == namespace
        self.deleted.append((kind, name))

    def chaos_status(self, kind, name, namespace):
        created = any(n == name for _, n, _ in self.created)
        deleted = any(n == name for _, n in self.deleted)
        exists = created and (not deleted or (self.sticky and name not in self.forced))
        return {"exists": exists, "injected": exists and self.inject_ok,
                "message": "" if self.inject_ok else "unable to set ip tables chains for pod podinfo"}

    def force_remove_finalizers(self, kind, name, namespace):
        self.forced.append(name)


class FakeMonitoring:
    """Simulace: porucha shodí cílové služby (pokud `breaks`), alert přijde 60 s po výpadku, pokud pravidlo existuje."""

    def __init__(self, clock, cluster, rules=("ClusterRadarChaosTargetDown",), breaks=True, recovers=True, healthy=True):
        self.clock, self.cluster = clock, cluster
        self.rules, self.breaks, self.recovers, self.healthy = set(rules), breaks, recovers, healthy
        self.down_at = None
        self.up_at = None
        self.up_queries, self.alert_queries = [], []

    def _tick(self):
        if self.cluster.created and self.down_at is None and self.breaks and self.cluster.inject_ok:
            self.down_at = self.clock()
        if self.cluster.deleted and self.up_at is None and self.recovers:
            self.up_at = self.clock() + 30

    def rule_exists(self, alert):
        return alert in self.rules

    def _up(self):
        if not self.healthy:
            return False
        if self.down_at is None:
            return True
        return self.up_at is not None and self.clock() >= self.up_at

    def target_up(self, namespace, services):
        self._tick()
        self.up_queries.append((namespace, tuple(services)))
        return {s: self._up() for s in services}

    def alert_firing(self, alert, labels=None):
        self._tick()
        self.alert_queries.append((alert, labels))
        if alert not in self.rules or self.down_at is None:
            return False
        down = self.clock() >= self.down_at + 60
        recovered = self.up_at is not None and self.clock() >= self.up_at + 40
        return down and not recovered
