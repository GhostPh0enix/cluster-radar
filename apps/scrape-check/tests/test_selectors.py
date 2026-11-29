from scrape_check.selectors import (
    match_label_selector, monitor_covers_namespace, prometheus_selects, prometheus_selects_namespace,
)


def test_match_labels_and_expressions():
    labels = {"app": "podinfo", "tier": "web"}
    assert match_label_selector({}, labels)
    assert match_label_selector({"matchLabels": {"app": "podinfo"}}, labels)
    assert not match_label_selector({"matchLabels": {"app": "pod-info"}}, labels)
    assert match_label_selector({"matchExpressions": [{"key": "tier", "operator": "In", "values": ["web"]}]}, labels)
    assert not match_label_selector({"matchExpressions": [{"key": "tier", "operator": "NotIn", "values": ["web"]}]}, labels)
    assert match_label_selector({"matchExpressions": [{"key": "x", "operator": "DoesNotExist"}]}, labels)
    assert not match_label_selector({"matchExpressions": [{"key": "x", "operator": "Exists"}]}, labels)


def test_monitor_namespace_selector():
    m = {"metadata": {"namespace": "a"}, "spec": {}}
    assert monitor_covers_namespace(m, "a") and not monitor_covers_namespace(m, "b")
    m["spec"]["namespaceSelector"] = {"matchNames": ["b"]}
    assert monitor_covers_namespace(m, "b") and not monitor_covers_namespace(m, "a")
    m["spec"]["namespaceSelector"] = {"any": True}
    assert monitor_covers_namespace(m, "zzz")


def test_prometheus_operator_nil_semantics():
    # nil serviceMonitorSelector selects nothing, {} selects everything
    assert not prometheus_selects(None, {"release": "kps"})
    assert prometheus_selects({}, {})
    # nil *NamespaceSelector = only the Prometheus namespace, {} = all
    assert prometheus_selects_namespace(None, "monitoring", "monitoring", {})
    assert not prometheus_selects_namespace(None, "scn-00", "monitoring", {})
    assert prometheus_selects_namespace({}, "scn-00", "monitoring", {})
    assert prometheus_selects_namespace({"matchLabels": {"team": "x"}}, "scn-00", "monitoring", {"team": "x"})
