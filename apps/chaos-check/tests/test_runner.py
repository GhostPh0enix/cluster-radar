"""Běh K1–K4 s falešným časem, clusterem a monitoringem (spec 60, Testy)."""

import time

import pytest
from starlette.testclient import TestClient

from chaos_check.api import Service, create_app
from chaos_check.clients import ClientError, duration_s, validate_scenarios
from chaos_check.config import Config
from chaos_check.runner import Run

CFG = Config("http://prom", "http://am", "scn-chaos", "chaos-scenarios", "podinfo", poll_s=10, port=8080)

K1 = {"id": "K1", "title": "Pád", "kind": "PodChaos", "duration": "3m", "spec": {"action": "pod-failure", "mode": "all"},
      "expected_alert": "ClusterRadarChaosTargetDown", "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "pass"}
K4 = {**K1, "id": "K4", "kind": "StressChaos", "spec": {"mode": "all"}, "expected_alert": "ClusterRadarChaosCpuSaturated",
      "expected_result": "fail"}


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeCluster:
    def __init__(self, scenarios=(K1, K4), fail_create=False, inject_ok=True, sticky=False):
        self.scenarios = list(scenarios)
        self.created, self.deleted, self.forced = [], [], []
        self.fail_create = fail_create
        self.inject_ok, self.sticky = inject_ok, sticky
        self.active_since = None

    def load_scenarios(self):
        return self.scenarios

    def create_chaos(self, kind, name, spec):
        if self.fail_create:
            raise ClientError("nejde vytvořit")
        self.created.append((kind, name, spec))

    def delete_chaos(self, kind, name):
        self.deleted.append((kind, name))

    def chaos_status(self, kind, name):
        created = any(n == name for _, n, _ in self.created)
        deleted = any(n == name for _, n in self.deleted)
        exists = created and (not deleted or (self.sticky and name not in self.forced))
        return {"exists": exists, "injected": exists and self.inject_ok,
                "message": "" if self.inject_ok else "unable to set ip tables chains for pod podinfo"}

    def force_remove_finalizers(self, kind, name):
        self.forced.append(name)


class FakeMonitoring:
    """Simulace: porucha shodí target (pokud `breaks`), alert přijde 60 s po výpadku, pokud pravidlo existuje."""

    def __init__(self, clock, cluster, rules=("ClusterRadarChaosTargetDown",), breaks=True, recovers=True, healthy=True):
        self.clock, self.cluster = clock, cluster
        self.rules, self.breaks, self.recovers, self.healthy = set(rules), breaks, recovers, healthy
        self.down_at = None
        self.up_at = None

    def _tick(self):
        if self.cluster.created and self.down_at is None and self.breaks and self.cluster.inject_ok:
            self.down_at = self.clock()
        if self.cluster.deleted and self.up_at is None and self.recovers:
            self.up_at = self.clock() + 30

    def rule_exists(self, alert):
        return alert in self.rules

    def target_up(self):
        self._tick()
        if not self.healthy:
            return False
        if self.down_at is None:
            return True
        return self.up_at is not None and self.clock() >= self.up_at

    def alert_firing(self, alert):
        self._tick()
        if alert not in self.rules or self.down_at is None:
            return False
        down = self.clock() >= self.down_at + 60
        recovered = self.up_at is not None and self.clock() >= self.up_at + 40
        return down and not recovered


def run(scenario, **mon_kwargs):
    clock = Clock()
    cluster = FakeCluster(fail_create=mon_kwargs.pop("fail_create", False), inject_ok=mon_kwargs.pop("inject_ok", True),
                          sticky=mon_kwargs.pop("sticky", False))
    mon = FakeMonitoring(clock, cluster, **mon_kwargs)
    state = Run(scenario, CFG, cluster, mon, clock=clock, sleep=clock.sleep).execute()
    return state, cluster


def checks(state):
    return {f["check"]: f["status"] for f in state["findings"]}


def test_k1_alert_fires_and_recovers():
    state, cluster = run(K1)
    assert state["status"] == "done" and state["result"] == "pass" and state["matches_expectation"] is True
    assert checks(state) == {"alert_rule_present": "pass", "preflight_healthy": "pass", "chaos_injected": "pass",
                             "alert_fired": "pass", "service_recovered": "pass", "alert_resolved": "pass"}
    kind, name, spec = cluster.created[0]
    assert kind == "PodChaos" and spec["selector"] == {"namespaces": ["scn-chaos"], "labelSelectors": {"app": "podinfo"}}
    assert spec["duration"] == "3m" and cluster.deleted == [("PodChaos", name)]
    events = [e["event"] for e in state["timeline"]]
    assert events[:3] == ["preflight", "chaos_started", "alert_fired"] and "alert_resolved" in events
    fired = next(e for e in state["timeline"] if e["event"] == "alert_fired")
    assert 60 <= fired["offset_s"] <= 70


def test_k4_missing_rule_is_blind_spot():
    state, cluster = run(K4)
    assert checks(state)["alert_rule_present"] == "fail"
    assert checks(state)["alert_fired"] == "fail"
    assert checks(state)["alert_resolved"] == "skip"
    assert state["result"] == "fail" and state["matches_expectation"] is True
    assert cluster.deleted  # porucha uklizena


def test_preflight_unhealthy_does_not_inject():
    state, cluster = run(K1, healthy=False)
    assert checks(state)["preflight_healthy"] == "fail"
    assert cluster.created == [] and state["result"] == "fail"


def test_no_recovery():
    state, _ = run(K1, recovers=False)
    assert checks(state)["service_recovered"] == "fail"
    assert checks(state)["alert_resolved"] == "fail"


def test_create_error_reports_error():
    state, cluster = run(K1, fail_create=True)
    assert state["status"] == "error" and "nejde vytvořit" in state["error"]
    assert cluster.deleted == []


def test_cleanup_after_unexpected_error():
    clock = Clock()
    cluster = FakeCluster()
    mon = FakeMonitoring(clock, cluster)

    def boom(_):
        raise ZeroDivisionError

    state = Run(K1, CFG, cluster, mon, clock=clock, sleep=boom).execute()
    assert state["status"] == "error"
    assert cluster.deleted and any(e["event"] == "cleanup" for e in state["timeline"])


def test_validation_and_duration():
    assert duration_s("3m") == 180 and duration_s("45s") == 45
    with pytest.raises(ClientError):
        validate_scenarios([{**K1, "kind": "KernelChaos"}])
    with pytest.raises(ClientError):
        validate_scenarios([{**K1, "duration": "3h"}])


def test_api_conflict_and_404():
    class SlowRun(Run):
        def execute(self):
            time.sleep(0.5)
            self.state["status"] = "done"
            return self.state

    cluster = FakeCluster()
    service = Service(CFG, cluster, FakeMonitoring(Clock(), cluster), run_factory=SlowRun)
    client = TestClient(create_app(service))
    assert [s["id"] for s in client.get("/api/v1/scenarios").json()] == ["K1", "K4"]
    r = client.post("/api/v1/run", json={"scenario": "K1"})
    assert r.status_code == 202
    assert client.post("/api/v1/run", json={"scenario": "K4"}).status_code == 409
    assert client.post("/api/v1/run", json={"scenario": "K9"}).status_code == 404
    assert client.get(f"/api/v1/runs/{r.json()['run_id']}").json()["scenario"]["id"] == "K1"
    assert client.get("/healthz").json() == {"status": "ok"}


def test_injection_failure_is_error_not_blind_spot():
    state, cluster = run(K1, inject_ok=False, sticky=True)
    assert state["status"] == "error" and "ip tables" in state["error"]
    assert checks(state)["chaos_injected"] == "error"
    assert "alert_fired" not in checks(state)  # nepředstírá slepé místo
    assert cluster.forced  # neprojevenou poruchu drží finalizer -> odebrán
    assert any(e["event"] == "cleanup_forced" for e in state["timeline"])


def test_networkpolicy_fault_uses_pod_selector():
    np = {**K1, "id": "K2", "kind": "NetworkPolicy", "spec": {"policyTypes": ["Ingress"], "ingress": []}}
    state, cluster = run(np)
    kind, _, spec = cluster.created[0]
    assert kind == "NetworkPolicy" and spec["podSelector"] == {"matchLabels": {"app": "podinfo"}}
    assert "selector" not in spec and "duration" not in spec
    assert state["result"] == "pass"


def test_sticky_injected_chaos_is_not_forced():
    state, cluster = run(K1, sticky=True)
    assert cluster.forced == []
    assert any(e["event"] == "cleanup_pending" for e in state["timeline"])
