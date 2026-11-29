"""Label selector semantics of Kubernetes and prometheus-operator."""


def match_label_selector(sel: dict | None, labels: dict | None) -> bool:
    """Kubernetes LabelSelector. `{}` matches everything. `None` is handled by the caller (meaning differs)."""
    labels = labels or {}
    sel = sel or {}
    for k, v in (sel.get("matchLabels") or {}).items():
        if labels.get(k) != v:
            return False
    for expr in sel.get("matchExpressions") or []:
        key, op, values = expr.get("key"), expr.get("operator"), expr.get("values") or []
        if op == "In" and labels.get(key) not in values:
            return False
        if op == "NotIn" and key in labels and labels[key] in values:
            return False
        if op == "Exists" and key not in labels:
            return False
        if op == "DoesNotExist" and key in labels:
            return False
    return True


def monitor_covers_namespace(monitor: dict, namespace: str) -> bool:
    """ServiceMonitor/PodMonitor `spec.namespaceSelector`: unset = only the monitor's own namespace."""
    own = (monitor.get("metadata") or {}).get("namespace")
    nss = (monitor.get("spec") or {}).get("namespaceSelector") or {}
    if nss.get("any"):
        return True
    names = nss.get("matchNames") or []
    if names:
        return namespace in names
    return namespace == own


def prometheus_selects(selector: dict | None, labels: dict | None) -> bool:
    """Prometheus CR `serviceMonitorSelector`/`podMonitorSelector`: nil selects nothing, `{}` selects all."""
    if selector is None:
        return False
    return match_label_selector(selector, labels)


def prometheus_selects_namespace(ns_selector: dict | None, monitor_ns: str, prometheus_ns: str,
                                 ns_labels: dict | None) -> bool:
    """Prometheus CR `*NamespaceSelector`: nil = only the Prometheus namespace, `{}` = all namespaces."""
    if ns_selector is None:
        return monitor_ns == prometheus_ns
    return match_label_selector(ns_selector, ns_labels)


def fmt_selector(sel: dict | None) -> str:
    if sel is None:
        return "nil"
    parts = [f"{k}={v}" for k, v in (sel.get("matchLabels") or {}).items()]
    for e in sel.get("matchExpressions") or []:
        vals = ",".join(e.get("values") or [])
        parts.append(f"{e.get('key')} {e.get('operator')} ({vals})" if vals else f"{e.get('key')} {e.get('operator')}")
    return ", ".join(parts) if parts else "{} (vše)"


def fmt_labels(labels: dict | None) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted((labels or {}).items())) or "(žádné)"
