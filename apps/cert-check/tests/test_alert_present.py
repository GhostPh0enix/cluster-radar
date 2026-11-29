"""CC6 alert_present (spec 20): pravidla alertů na vypršení z Prometheu, pokrytí hostu."""

from cert_check import alerts, checks
from cert_check.discovery import Target

T = Target("Ingress", "web", "app", "app.example.test", "web", "app-tls")


def fake_get(rules, hosts, fail=False):
    def get(url, timeout):
        if fail:
            raise OSError("connection refused")
        if "/api/v1/rules" in url:
            return {"data": {"groups": [{"name": "g", "rules": rules}]}}
        return {"data": {"result": [{"metric": {"host": h}, "value": [0, "1"]} for h in hosts]}}
    return get


def rule(name, query, health="ok"):
    return {"name": name, "query": query, "health": health, "type": "alerting"}


OWN = rule("ClusterRadarCertExpiring", "(clusterradar_cert_not_after_timestamp_seconds - time()) / 86400 < 7")
X509 = rule("CertExpiringSoon", "(x509_cert_not_after - time()) < 86400 * 21")
OTHER = rule("KubePodCrashLooping", "rate(kube_pod_container_status_restarts_total[5m]) > 0")


def cc6(info):
    return checks.cc6_alert_present(T, info)


def test_not_configured_is_skip():
    assert cc6(alerts.collect(None))["status"] == "skip"


def test_prometheus_down_is_error():
    f = cc6(alerts.collect("http://prom", get=fake_get([], [], fail=True)))
    assert f["status"] == "error" and "connection refused" in f["evidence"][0]["result"]


def test_no_expiry_rule_is_fail():
    f = cc6(alerts.collect("http://prom", get=fake_get([OTHER], [])))
    assert f["status"] == "fail"


def test_own_rule_with_data_is_pass():
    f = cc6(alerts.collect("http://prom", get=fake_get([OWN, OTHER], ["app.example.test"])))
    assert f["status"] == "pass" and "ClusterRadarCertExpiring" in f["message"]


def test_own_rule_without_data_is_warn():
    f = cc6(alerts.collect("http://prom", get=fake_get([OWN], ["other.test"])))
    assert f["status"] == "warn"


def test_foreign_rule_is_pass_with_medium_confidence():
    f = cc6(alerts.collect("http://prom", get=fake_get([X509], [])))
    assert f["status"] == "pass" and f["confidence"] == "medium"


def test_broken_rule_is_ignored():
    f = cc6(alerts.collect("http://prom", get=fake_get([{**OWN, "health": "err"}], ["app.example.test"])))
    assert f["status"] == "fail"
