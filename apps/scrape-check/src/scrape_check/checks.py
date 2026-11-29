"""Checks SC1–SC8 (spec 30). Deterministic walk of the scrape path for one Service.

Every check returns one finding (spec 01). Checks share state through `Ctx`; a check whose input
from an earlier check is missing returns `skip`. The checks give clues, they do not name a root cause.
"""

from dataclasses import dataclass, field

from .selectors import (
    fmt_labels, fmt_selector, match_label_selector, monitor_covers_namespace,
    prometheus_selects, prometheus_selects_namespace,
)

MODULE = "scrape-check"
CHECKS = [
    "service_exists",          # SC1
    "endpoints_ready",         # SC2
    "scrape_config_present",   # SC3
    "scrape_port_match",       # SC4
    "selected_by_prometheus",  # SC5
    "target_active",           # SC6
    "target_healthy",          # SC7
    "series_present",          # SC8
]
CHECK_ID = {c: f"SC{i}" for i, c in enumerate(CHECKS, 1)}
MAX_RESULT = 2000
MAX_EVIDENCE_ITEMS = 10

# Stable phrases in SC3 messages: the baseline (and people) tell the two SC3 failures apart by them.
MSG_NO_MONITOR = "Žádný ServiceMonitor ani PodMonitor"
MSG_SELECTOR_MISMATCH = "selector neodpovídá"


def _cut(s: str) -> str:
    return s if len(s) <= MAX_RESULT else s[: MAX_RESULT - 1] + "…"


@dataclass
class Ctx:
    namespace: str
    service_name: str
    prometheus_cr: tuple[str, str]
    series_window: str = "10m"
    service: dict | None = None
    pods: list[dict] | None = None
    monitors: list[tuple[str, dict]] = field(default_factory=list)        # SC3: (kind, obj) matching the Service
    valid_monitors: list[tuple[str, dict]] = field(default_factory=list)  # SC4: with an existing port
    targets: list[dict] = field(default_factory=list)                     # SC6: active Prometheus targets
    _ns_labels: dict = field(default_factory=dict)

    @property
    def target(self) -> dict:
        return {"kind": "Service", "namespace": self.namespace, "name": self.service_name}

    @property
    def ref(self) -> str:
        return f"{self.namespace}/{self.service_name}"


def finding(ctx: Ctx, check: str, status: str, message: str, evidence=(), confidence: str | None = None) -> dict:
    if confidence is None:
        confidence = "low" if status == "error" else "high"
    return {
        "module": MODULE,
        "check": check,
        "status": status,
        "confidence": confidence,
        "target": ctx.target,
        "message": message,
        "evidence": [{"source": s, "query": _cut(str(q)), "result": _cut(str(r))} for s, q, r in evidence],
    }


def skipped(ctx: Ctx, check: str, needs: str) -> dict:
    return finding(ctx, check, "skip", f"Nespuštěno: chybí výsledek kontroly {CHECK_ID[needs]} ({needs}).")


def errored(ctx: Ctx, check: str, e: Exception) -> dict:
    return finding(ctx, check, "error", f"Kontrolu nešlo provést: {type(e).__name__}: {e}",
                   [("k8s" if "Kube" in type(e).__name__ else "prometheus", check, f"{type(e).__name__}: {e}")])


def _name(obj: dict) -> str:
    md = obj.get("metadata") or {}
    return f"{md.get('namespace')}/{md.get('name')}"


def _labels(obj: dict | None) -> dict:
    return ((obj or {}).get("metadata") or {}).get("labels") or {}


def _service_pods(ctx: Ctx, kube) -> list[dict]:
    """Pods in the namespace selected by the Service selector (cached)."""
    if ctx.pods is None:
        ctx.pods = kube.list_pods(ctx.namespace)
    sel = ((ctx.service or {}).get("spec") or {}).get("selector") or {}
    if not sel:
        return []
    return [p for p in ctx.pods if all(_labels(p).get(k) == v for k, v in sel.items())]


# --- SC1 ---------------------------------------------------------------------------------------

def sc1_service_exists(ctx: Ctx, kube, prom) -> dict:
    c = "service_exists"
    q = f"service {ctx.ref}"
    svc = kube.get_service(ctx.namespace, ctx.service_name)
    if svc is None:
        return finding(ctx, c, "fail", f"Service {ctx.ref} neexistuje.", [("k8s", q, "NotFound")])
    ctx.service = svc
    ports = ", ".join(f"{p.get('name') or '-'}:{p.get('port')}" for p in (svc.get("spec") or {}).get("ports") or [])
    return finding(ctx, c, "pass", f"Service {ctx.ref} existuje.",
                   [("k8s", q, f"labels: {fmt_labels(_labels(svc))}; porty: {ports or '(žádné)'}")])


# --- SC2 ---------------------------------------------------------------------------------------

def sc2_endpoints_ready(ctx: Ctx, kube, prom) -> dict:
    c = "endpoints_ready"
    q = f"endpointslices -n {ctx.namespace} -l kubernetes.io/service-name={ctx.service_name}"
    slices = kube.list_endpointslices(ctx.namespace, ctx.service_name)
    ready = not_ready = 0
    for s in slices:
        for ep in s.get("endpoints") or []:
            n = len(ep.get("addresses") or [])
            # Kubernetes: a missing `ready` condition means ready.
            if (ep.get("conditions") or {}).get("ready") is False:
                not_ready += n
            else:
                ready += n
    ev = [("k8s", q, f"slices={len(slices)}, ready={ready}, not_ready={not_ready}")]
    if ready:
        return finding(ctx, c, "pass", f"Service má {ready} ready adres(u).", ev)

    sel = (ctx.service.get("spec") or {}).get("selector") or {}
    if ctx.pods is None:
        ctx.pods = kube.list_pods(ctx.namespace)
    selected = _service_pods(ctx, kube)
    ev.append(("k8s", f"service {ctx.ref} spec.selector", fmt_labels(sel)))
    pods = [f"{(p.get('metadata') or {}).get('name')}: {fmt_labels(_labels(p))}" for p in ctx.pods[:MAX_EVIDENCE_ITEMS]]
    ev.append(("k8s", f"pods -n {ctx.namespace} (labely)", "; ".join(pods) or "(žádné pody)"))
    if not sel:
        msg = "Service nemá selector ani ready endpoint."
    elif not selected:
        msg = f"Service nemá žádný ready endpoint: selector {fmt_labels(sel)} nevybírá žádný pod v namespace."
    else:
        msg = f"Service nemá žádný ready endpoint: {len(selected)} vybraných podů není ready."
    return finding(ctx, c, "fail", msg, ev)


# --- SC3 ---------------------------------------------------------------------------------------

def sc3_scrape_config_present(ctx: Ctx, kube, prom) -> dict:
    c = "scrape_config_present"
    svc_labels = _labels(ctx.service)
    sms = [m for m in kube.list_servicemonitors() if monitor_covers_namespace(m, ctx.namespace)]
    pms = [m for m in kube.list_podmonitors() if monitor_covers_namespace(m, ctx.namespace)]
    pods = _service_pods(ctx, kube) if pms else []

    ctx.monitors = [("ServiceMonitor", m) for m in sms
                    if match_label_selector((m.get("spec") or {}).get("selector"), svc_labels)]
    ctx.monitors += [("PodMonitor", m) for m in pms
                     if any(match_label_selector((m.get("spec") or {}).get("selector"), _labels(p)) for p in pods)]

    ev = [("k8s", f"{kind} {_name(m)} spec.selector", fmt_selector((m.get("spec") or {}).get("selector")))
          for kind, m in [("ServiceMonitor", m) for m in sms] + [("PodMonitor", m) for m in pms]][:MAX_EVIDENCE_ITEMS]
    ev.append(("k8s", f"service {ctx.ref} labels", fmt_labels(svc_labels)))

    if ctx.monitors:
        names = ", ".join(f"{k} {_name(m)}" for k, m in ctx.monitors)
        return finding(ctx, c, "pass", f"Service odpovídá {names}.", ev)

    if not sms and not pms:
        ann = (ctx.service.get("metadata") or {}).get("annotations") or {}
        if str(ann.get("prometheus.io/scrape", "")).lower() == "true":
            ev.append(("k8s", f"service {ctx.ref} annotations", "prometheus.io/scrape=true"))
            return finding(ctx, c, "warn",
                           f"{MSG_NO_MONITOR} pro namespace {ctx.namespace}. Service má anotaci "
                           "prometheus.io/scrape, ale kps anotace nečte.", ev)
        return finding(ctx, c, "fail", f"{MSG_NO_MONITOR} nepokrývá namespace {ctx.namespace}.", ev)

    return finding(ctx, c, "fail",
                   f"Monitor v namespace existuje, ale jeho {MSG_SELECTOR_MISMATCH} labelům Service "
                   f"({fmt_labels(svc_labels)}).", ev)


# --- SC4 ---------------------------------------------------------------------------------------

def _sm_endpoint_ok(ep: dict, svc_ports: list[dict]) -> bool:
    if ep.get("port"):
        return any(p.get("name") == ep["port"] for p in svc_ports)
    tp = ep.get("targetPort")  # deprecated, number or name of the target (container) port
    if tp is not None:
        return any(str(p.get("targetPort")) == str(tp) or str(p.get("port")) == str(tp) for p in svc_ports)
    return False


def _pm_endpoint_ok(ep: dict, pods: list[dict]) -> bool:
    cports = [cp for p in pods for ct in (p.get("spec") or {}).get("containers") or [] for cp in ct.get("ports") or []]
    if ep.get("port"):
        return any(cp.get("name") == ep["port"] for cp in cports)
    if ep.get("portNumber") is not None:
        return any(cp.get("containerPort") == ep["portNumber"] for cp in cports)
    return False


def _ep_port(ep: dict) -> str:
    return str(ep.get("port") or ep.get("targetPort") or ep.get("portNumber") or "?")


def sc4_scrape_port_match(ctx: Ctx, kube, prom) -> dict:
    c = "scrape_port_match"
    if not ctx.monitors:
        return skipped(ctx, c, "scrape_config_present")
    svc_ports = (ctx.service.get("spec") or {}).get("ports") or []
    pods = None
    ev = [("k8s", f"service {ctx.ref} spec.ports",
           ", ".join(f"{p.get('name') or '-'}:{p.get('port')}->{p.get('targetPort')}" for p in svc_ports) or "(žádné)")]
    bad = []
    ctx.valid_monitors = []
    for kind, m in ctx.monitors:
        spec = m.get("spec") or {}
        if kind == "ServiceMonitor":
            eps = spec.get("endpoints") or []
            ok = [e for e in eps if _sm_endpoint_ok(e, svc_ports)]
        else:
            if pods is None:
                pods = _service_pods(ctx, kube)
            eps = spec.get("podMetricsEndpoints") or []
            ok = [e for e in eps if _pm_endpoint_ok(e, pods)]
        ev.append(("k8s", f"{kind} {_name(m)} porty endpointů", ", ".join(_ep_port(e) for e in eps) or "(žádné)"))
        if ok:
            ctx.valid_monitors.append((kind, m))
        else:
            bad.append(f"{kind} {_name(m)} (port {', '.join(_ep_port(e) for e in eps) or '?'})")

    if ctx.valid_monitors:
        msg = "Port z monitoru existuje v Service."
        if bad:
            return finding(ctx, c, "warn", f"{msg} Ale neexistuje u: {'; '.join(bad)}.", ev)
        return finding(ctx, c, "pass", msg, ev)
    names = ", ".join(p.get("name") or str(p.get("port")) for p in svc_ports) or "žádné"
    return finding(ctx, c, "fail", f"Port z monitoru neexistuje v Service (porty Service: {names}): {'; '.join(bad)}.", ev)


# --- SC5 ---------------------------------------------------------------------------------------

def sc5_selected_by_prometheus(ctx: Ctx, kube, prom) -> dict:
    c = "selected_by_prometheus"
    if not ctx.valid_monitors:
        return skipped(ctx, c, "scrape_port_match")
    p_ns, p_name = ctx.prometheus_cr
    cr = kube.get_prometheus(p_ns, p_name)
    if cr is None:
        return finding(ctx, c, "error", f"Prometheus CR {p_ns}/{p_name} nebyl nalezen (PROMETHEUS_CR).",
                       [("k8s", f"prometheus {p_ns}/{p_name}", "NotFound")])
    spec = cr.get("spec") or {}
    ev = []
    selected, reasons = [], []
    for kind, m in ctx.valid_monitors:
        prefix = "serviceMonitor" if kind == "ServiceMonitor" else "podMonitor"
        sel, ns_sel = spec.get(f"{prefix}Selector"), spec.get(f"{prefix}NamespaceSelector")
        m_ns = (m.get("metadata") or {}).get("namespace")
        if m_ns not in ctx._ns_labels:
            ns_obj = kube.get_namespace(m_ns)
            ctx._ns_labels[m_ns] = _labels(ns_obj)
        lab_ok = prometheus_selects(sel, _labels(m))
        ns_ok = prometheus_selects_namespace(ns_sel, m_ns, p_ns, ctx._ns_labels[m_ns])
        ev.append(("k8s", f"prometheus {p_ns}/{p_name} spec.{prefix}Selector", fmt_selector(sel)))
        ev.append(("k8s", f"prometheus {p_ns}/{p_name} spec.{prefix}NamespaceSelector", fmt_selector(ns_sel)))
        ev.append(("k8s", f"{kind} {_name(m)} labels", fmt_labels(_labels(m))))
        if lab_ok and ns_ok:
            selected.append(f"{kind} {_name(m)}")
        elif not lab_ok:
            reasons.append(f"labely {kind} {_name(m)} ({fmt_labels(_labels(m))}) neodpovídají "
                           f"{prefix}Selector ({fmt_selector(sel)})")
        else:
            reasons.append(f"namespace {m_ns} neodpovídá {prefix}NamespaceSelector ({fmt_selector(ns_sel)})")
    # de-duplicate evidence lines (same CR selectors for several monitors)
    ev = list(dict.fromkeys(ev))
    if selected:
        return finding(ctx, c, "pass", f"Prometheus {p_ns}/{p_name} vybírá {', '.join(selected)}.", ev)
    return finding(ctx, c, "fail", f"Prometheus {p_ns}/{p_name} monitor nevybírá: {'; '.join(reasons)}.", ev)


# --- SC6 ---------------------------------------------------------------------------------------

def sc6_target_active(ctx: Ctx, kube, prom) -> dict:
    c = "target_active"
    data = prom.targets()
    pod_names = {(p.get("metadata") or {}).get("name") for p in (ctx.pods or [])}
    ctx.targets = []
    for t in data.get("activeTargets") or []:
        lab = t.get("labels") or {}
        if lab.get("namespace") != ctx.namespace:
            continue
        if lab.get("service") == ctx.service_name or (not lab.get("service") and lab.get("pod") in pod_names):
            ctx.targets.append(t)
    dropped = [d for d in data.get("droppedTargets") or []
               if (d.get("discoveredLabels") or {}).get("__meta_kubernetes_namespace") == ctx.namespace
               and (d.get("discoveredLabels") or {}).get("__meta_kubernetes_service_name") == ctx.service_name]
    q = f'/api/v1/targets?state=any namespace="{ctx.namespace}" service="{ctx.service_name}"'
    ev = [("prometheus", q, f"active={len(ctx.targets)}, dropped={len(dropped)}")]
    for t in ctx.targets[:MAX_EVIDENCE_ITEMS]:
        ev.append(("prometheus", f"target {t.get('scrapePool')}", f"scrapeUrl={t.get('scrapeUrl')} health={t.get('health')}"))
    if ctx.targets:
        return finding(ctx, c, "pass", f"Prometheus má pro Service {len(ctx.targets)} aktivní target(y).", ev)
    for d in dropped[:3]:
        dl = d.get("discoveredLabels") or {}
        ev.append(("prometheus", f"dropped target {d.get('scrapePool')}",
                   f"port={dl.get('__meta_kubernetes_endpoint_port_name')} address={dl.get('__address__')}"))
    return finding(ctx, c, "fail", "Prometheus nemá pro Service žádný aktivní target.", ev)


# --- SC7 ---------------------------------------------------------------------------------------

def sc7_target_healthy(ctx: Ctx, kube, prom) -> dict:
    c = "target_healthy"
    if not ctx.targets:
        return skipped(ctx, c, "target_active")
    by = {"up": [], "down": [], "unknown": []}
    for t in ctx.targets:
        by.setdefault(t.get("health") or "unknown", []).append(t)
    ev = []
    for t in (by["down"] + by["unknown"] + by["up"])[:MAX_EVIDENCE_ITEMS]:
        ev.append(("prometheus", f"target {t.get('scrapeUrl')}",
                   f"health={t.get('health')}; lastError={t.get('lastError') or '-'}; "
                   f"lastScrape={t.get('lastScrape')}; scrapeTimeout={t.get('scrapeTimeout')}"))
    n = len(ctx.targets)
    if by["down"] and not by["up"]:
        err = by["down"][0].get("lastError") or "bez chybové zprávy"
        return finding(ctx, c, "fail", f"Target je down: {err}", ev)
    if by["down"]:
        return finding(ctx, c, "warn", f"{len(by['down'])} z {n} targetů je down: {by['down'][0].get('lastError')}", ev)
    if not by["up"]:
        return finding(ctx, c, "warn", "Target zatím nebyl scrapován (health unknown).", ev)
    return finding(ctx, c, "pass", f"Target je up ({len(by['up'])} z {n}).", ev)


# --- SC8 ---------------------------------------------------------------------------------------

def series_query(ctx: Ctx) -> str:
    """Spec 30 (upraveno): jen vzorky, které Prometheus skutečně uložil ze scrapu targetu.
    Širší `{namespace,service}` najde i série kube-state-metrics (falešný pass) a je drahý."""
    t = ctx.targets[0].get("labels") or {}
    if t.get("service"):
        match = f'namespace="{ctx.namespace}",service="{ctx.service_name}"'
    else:
        match = f'namespace="{ctx.namespace}",job="{t.get("job")}"'
    return f"max(max_over_time(scrape_samples_scraped{{{match}}}[{ctx.series_window}]))"


def sc8_series_present(ctx: Ctx, kube, prom) -> dict:
    c = "series_present"
    if not ctx.targets:
        return skipped(ctx, c, "target_active")
    q = series_query(ctx)
    res = prom.query(q)
    value = None
    if res:
        try:
            value = float(res[0]["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            value = None
    ev = [("prometheus", q, "prázdný výsledek" if value is None else f"{value:g}")]
    if value and value > 0:
        return finding(ctx, c, "pass", f"Prometheus ukládá z targetu vzorky (max {value:g} za scrape, {ctx.series_window}).", ev)
    return finding(ctx, c, "fail", f"Prometheus za posledních {ctx.series_window} neuložil z targetu žádné vzorky.", ev)


ORDER = [
    ("service_exists", sc1_service_exists, None),
    ("endpoints_ready", sc2_endpoints_ready, "service_exists"),
    ("scrape_config_present", sc3_scrape_config_present, "service_exists"),
    ("scrape_port_match", sc4_scrape_port_match, None),
    ("selected_by_prometheus", sc5_selected_by_prometheus, None),
    ("target_active", sc6_target_active, "service_exists"),
    ("target_healthy", sc7_target_healthy, None),
    ("series_present", sc8_series_present, None),
]
