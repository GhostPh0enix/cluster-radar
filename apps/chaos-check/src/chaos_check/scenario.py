"""Scénář v2 (spec 61): normalizace, validace a plán běhu.

Validace bezpečnosti je tady, ne v agentovi ani ve webu:
- `normalize` = tvar scénáře (bez clusteru), starý tvar bez `target` → `CHAOS_NAMESPACE`/`CHAOS_SERVICE`,
- `resolve` = pravidla nad clusterem (povolený namespace, služby, pody, node) a plán, co se stane,
- `load_catalog` = scénáře z `CHAOS_NAMESPACE/chaos-scenarios` + ConfigMapy s labelem v povolených namespace.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any, Iterable

from .clients import CORDON_ANNOTATION, ClientError, Cluster, Monitoring, duration_s  # noqa: F401
from .config import Config

log = logging.getLogger("chaos_check")

KINDS = ("PodChaos", "StressChaos", "NetworkPolicy", "NodeFailure")
CHAOS_MESH_KINDS = {"PodChaos", "StressChaos", "NodeFailure"}   # NodeFailure = PodChaos se selektorem nodes
SOURCES = ("builtin", "user", "agent")

ALLOWED_LABEL = ("cluster-radar/chaos", "allowed")
SCENARIOS_LABEL = "cluster-radar/chaos-scenarios=true"
INJECT_ANNOTATION = ("chaos-mesh.org/inject", "enabled")
CONTROL_PLANE_LABEL = "node-role.kubernetes.io/control-plane"
# Nikdy, ani s labelem (spec 61, Bezpečnost). kube-* navíc celé.
DENY_NAMESPACES = frozenset({"kube-system", "kube-public", "kube-node-lease", "monitoring", "cluster-radar",
                             "kagent", "argocd", "chaos-mesh"})

MIN_DURATION_S, MAX_DURATION_S = 30, 300
MAX_SERVICES, MAX_PODS = 5, 20
MIN_WORKERS_LEFT = 2
MAX_TIMEOUT_S = 900

ID_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,30}[A-Za-z0-9])?$")
DNS_LABEL_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
NODE_RE = re.compile(r"^[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?$")
ALERT_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
LABEL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
FIELDS = ("id", "title", "description", "kind", "duration", "target", "spec", "expected_alert",
          "expected_alert_labels", "alert_timeout_s", "recovery_timeout_s", "expected_result", "source")


class ScenarioError(ValueError):
    """Scénář neprošel validací. `errors` = seznam zpráv pro uživatele (česky)."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# ---------------------------------------------------------------------------- tvar scénáře


def normalize(raw: Any, cfg: Config, *, default_source: str = "builtin", require_id: bool = True
              ) -> tuple[dict[str, Any], list[str]]:
    """Scénář → normalizovaný tvar v2 a varování. Chyby tvaru = ScenarioError (všechny najednou)."""
    if not isinstance(raw, dict):
        raise ScenarioError(["Scénář musí být objekt."])
    errors: list[str] = []
    warnings = [f"Neznámé pole {k!r} se ignoruje." for k in raw if k not in FIELDS]

    sid = raw.get("id")
    if sid is None or sid == "":
        sid = None
        if require_id:
            errors.append("Scénář nemá id.")
    elif not isinstance(sid, str) or not ID_RE.match(sid):
        errors.append(f"Neplatné id {sid!r} (písmena, číslice, pomlčky, nejvýš 32 znaků).")

    prefix = f"Scénář {sid}: " if isinstance(sid, str) else ""
    kind = raw.get("kind")
    if kind not in KINDS:
        errors.append(f"{prefix}nepodporovaný druh poruchy {kind!r} (povolené: {', '.join(KINDS)}).")

    duration = raw.get("duration")
    try:
        secs = duration_s(duration if duration is not None else "")
        if not MIN_DURATION_S <= secs <= MAX_DURATION_S:
            errors.append(f"Trvání {duration} je mimo rozsah 30s–5m.")
    except ValueError as exc:
        errors.append(f"{prefix}{exc}")

    target = _normalize_target(raw, cfg, kind, errors)

    spec = raw.get("spec")
    if spec is None:
        spec = {}
    if not isinstance(spec, dict):
        errors.append("spec musí být objekt.")
        spec = {}
    elif kind == "NodeFailure" and spec:
        errors.append("NodeFailure nemá spec (porucha je cordon + pod-failure na nodu).")
    for key in ("selector", "duration", "podSelector"):
        if key in spec:
            warnings.append(f"spec.{key} se ignoruje, chaos-check ho doplní podle target.")

    alert = raw.get("expected_alert")
    if not isinstance(alert, str) or not ALERT_RE.match(alert):
        errors.append("Chybí nebo je neplatný expected_alert (název pravidla alertu).")

    labels = raw.get("expected_alert_labels") or {}
    if not isinstance(labels, dict) or not all(
            isinstance(k, str) and LABEL_NAME_RE.match(k) and isinstance(v, str) for k, v in labels.items()):
        errors.append("expected_alert_labels musí být objekt {label: hodnota} s textovými hodnotami.")
        labels = {}

    timeouts = {}
    for key, default in (("alert_timeout_s", 180), ("recovery_timeout_s", 300)):
        value = raw.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_TIMEOUT_S:
            errors.append(f"{key} musí být celé číslo 1–{MAX_TIMEOUT_S}.")
            value = default
        timeouts[key] = value

    expected = raw.get("expected_result", "pass")
    if expected not in ("pass", "fail"):
        errors.append("expected_result musí být pass nebo fail.")

    source = raw.get("source", default_source)
    if source not in SOURCES:
        errors.append(f"source musí být jedno z {', '.join(SOURCES)}.")

    if errors:
        raise ScenarioError(errors)
    return {
        "id": sid,
        "title": str(raw.get("title") or sid or kind),
        "description": str(raw.get("description") or ""),
        "kind": kind,
        "duration": duration,
        "target": target,
        "spec": spec,
        "expected_alert": alert,
        "expected_alert_labels": labels,
        **timeouts,
        "expected_result": expected,
        "source": source,
    }, warnings


def _normalize_target(raw: dict[str, Any], cfg: Config, kind: Any, errors: list[str]) -> dict[str, Any]:
    target = raw.get("target")
    if target is None:  # starý tvar (K1–K4): testovací služba z konfigurace
        target = {"namespace": cfg.namespace, "services": [cfg.service], "node": None}
    if not isinstance(target, dict):
        errors.append("target musí být objekt {namespace, services, node}.")
        return {"namespace": None, "services": [], "node": None}
    ns = target.get("namespace")
    if not isinstance(ns, str) or not DNS_LABEL_RE.match(ns):
        errors.append(f"Neplatný target.namespace {ns!r}.")
    services = target.get("services")
    if not isinstance(services, list) or not services:
        errors.append("target.services musí být neprázdný seznam služeb.")
        services = []
    elif len(services) > MAX_SERVICES:
        errors.append(f"Nejvýš {MAX_SERVICES} služeb (scénář jich má {len(services)}).")
    bad = [s for s in services if not isinstance(s, str) or not DNS_LABEL_RE.match(s)]
    if bad:
        errors.append(f"Neplatné názvy služeb: {bad!r}.")
    if len(set(map(str, services))) != len(services):
        errors.append("target.services obsahuje duplicity.")
    node = target.get("node")
    if kind == "NodeFailure":
        node = node or "auto"
        if not isinstance(node, str) or not (node == "auto" or NODE_RE.match(node)):
            errors.append(f"Neplatný target.node {node!r} (jméno workeru nebo auto).")
    elif node not in (None, ""):
        errors.append("target.node patří jen ke kind NodeFailure.")
        node = None
    else:
        node = None
    return {"namespace": ns, "services": list(services), "node": node}


# ---------------------------------------------------------------------------- namespace a nody


def is_denied(namespace: str) -> bool:
    return namespace in DENY_NAMESPACES or namespace.startswith("kube-")


def allowed_namespaces(cfg: Config, namespaces: Iterable[dict[str, Any]]) -> list[str]:
    """Namespace s labelem cluster-radar/chaos=allowed + CHAOS_NAMESPACE, nikdy chráněné."""
    key, value = ALLOWED_LABEL
    names = {n["name"] for n in namespaces if (n.get("labels") or {}).get(key) == value}
    names.add(cfg.namespace)
    return sorted(n for n in names if not is_denied(n))


def is_worker(node: dict[str, Any]) -> bool:
    return CONTROL_PLANE_LABEL not in (node.get("labels") or {})


def node_problems(nodes: list[dict[str, Any]], name: str) -> list[str]:
    """Proč node nejde vyřadit (prázdné = jde). Spec 61, NodeFailure bod 1."""
    node = next((n for n in nodes if n["name"] == name), None)
    if node is None:
        return [f"Node {name} neexistuje."]
    problems = []
    if not is_worker(node):
        problems.append(f"Node {name} je control-plane, výpadek jde simulovat jen na workeru.")
    if not node.get("ready"):
        problems.append(f"Node {name} není Ready.")
    if node.get("unschedulable"):
        problems.append(f"Node {name} už je vyřazený (cordon).")
    left = [n for n in nodes if n["name"] != name and is_worker(n) and n.get("ready") and not n.get("unschedulable")]
    if len(left) < MIN_WORKERS_LEFT:
        problems.append(f"Po vyřazení {name} by zůstalo {len(left)} schedulable workerů, potřeba aspoň {MIN_WORKERS_LEFT}.")
    return problems


# ---------------------------------------------------------------------------- validace nad clusterem


def resolve(s: dict[str, Any], cfg: Config, cluster: Cluster, monitoring: Monitoring | None
            ) -> tuple[list[str], dict[str, Any]]:
    """Pravidla z Bezpečnosti nad clusterem a plán běhu. Chyby = ScenarioError, varování = seznam."""
    errors: list[str] = []
    warnings: list[str] = []
    target = s["target"]
    ns = target["namespace"]

    namespaces = {n["name"]: n for n in cluster.namespaces()}
    allowed = allowed_namespaces(cfg, namespaces.values())
    if is_denied(ns):
        raise ScenarioError([f"Namespace {ns} je chráněný, porucha v něm není dovolená."])
    if ns not in namespaces:
        raise ScenarioError([f"Namespace {ns} neexistuje."])
    if ns not in allowed:
        raise ScenarioError([f"Namespace {ns} nemá label {ALLOWED_LABEL[0]}={ALLOWED_LABEL[1]}, porucha v něm není dovolená."])
    akey, aval = INJECT_ANNOTATION
    if s["kind"] in CHAOS_MESH_KINDS and (namespaces[ns].get("annotations") or {}).get(akey) != aval:
        warnings.append(f"Namespace {ns} nemá anotaci {akey}={aval}, Chaos Mesh v něm poruchu nevyvolá.")

    services: list[dict[str, Any]] = []
    pods: dict[str, dict[str, Any]] = {}
    for name in target["services"]:
        svc = cluster.get_service(ns, name)
        if svc is None:
            errors.append(f"Služba {ns}/{name} neexistuje.")
            continue
        selector = svc.get("selector") or {}
        if not selector:
            errors.append(f"Služba {ns}/{name} nemá selector, pody nejde určit.")
            continue
        svc_pods = cluster.list_pods(ns, selector=selector)
        if not svc_pods:
            warnings.append(f"Služba {ns}/{name} nemá žádný běžící pod.")
        for p in svc_pods:
            pods[p["name"]] = p
        services.append({"name": name, "selector": selector, "pods": len(svc_pods),
                         "_nodes": [p.get("node") for p in svc_pods]})
    if len(pods) > MAX_PODS:
        errors.append(f"Cílové služby mají {len(pods)} podů, dovoleno nejvýš {MAX_PODS}.")

    plan: dict[str, Any] = {
        "kind": s["kind"],
        "namespace": ns,
        "services": services,
        "pods": len(pods),
        "node": None,
        "duration_s": duration_s(s["duration"]),
        "expected_alert": s["expected_alert"],
        "rule_exists": None,
    }

    if s["kind"] == "NodeFailure" and not errors:
        nodes = cluster.list_nodes()
        on_node = Counter(p.get("node") for p in pods.values())
        if target["node"] == "auto":
            candidates = [n["name"] for n in nodes if is_worker(n) and not node_problems(nodes, n["name"])]
            if not candidates:
                errors.append(f"Žádný worker nejde vyřadit (musí být Ready a zůstat aspoň {MIN_WORKERS_LEFT} schedulable workery).")
            else:
                node = sorted(candidates, key=lambda n: (-on_node[n], n))[0]
                plan.update(node=node, node_auto=True)
        else:
            problems = node_problems(nodes, target["node"])
            errors.extend(problems)
            if not problems:
                plan.update(node=target["node"], node_auto=False)
        if plan["node"]:
            node = plan["node"]
            for svc in services:
                svc["pods_on_node"] = sum(1 for n in svc["_nodes"] if n == node)
            plan["namespaces"] = allowed
            plan["node_pods"] = sum(len(cluster.list_pods(a, node=node)) for a in allowed)
            if on_node[node] == 0:
                warnings.append(f"Na nodu {node} neběží žádný pod cílových služeb, výpadek se jich nedotkne.")
            missing = [a for a in allowed if (namespaces.get(a, {}).get("annotations") or {}).get(akey) != aval]
            if missing:
                warnings.append(f"Bez anotace {akey}={aval} (Chaos Mesh je vynechá): {', '.join(missing)}.")

    for svc in services:
        svc.pop("_nodes", None)
    if errors:
        raise ScenarioError(errors)

    if monitoring is not None:
        try:
            plan["rule_exists"] = monitoring.rule_exists(s["expected_alert"])
        except ClientError as exc:
            warnings.append(f"Pravidla alertů nejde ověřit: {exc}")
        if plan["rule_exists"] is False:
            warnings.append(f"Pravidlo {s['expected_alert']} v Prometheu neexistuje, alert nepřijde"
                            + (" (scénář hledá slepé místo)." if s["expected_result"] == "fail"
                               else ". Pokud hledáte slepé místo, nastavte expected_result: fail."))
    if not s["expected_alert_labels"] and ns != cfg.namespace:
        warnings.append("Bez expected_alert_labels se počítá alert z kteréhokoli namespace.")
    return warnings, plan


# ---------------------------------------------------------------------------- katalog


def load_catalog(cfg: Config, cluster: Cluster) -> list[dict[str, Any]]:
    """Scénáře z CHAOS_NAMESPACE/chaos-scenarios (chyba = výjimka, jako dřív) a z ConfigMap s labelem
    cluster-radar/chaos-scenarios=true v povolených namespace (vadný scénář se přeskočí). Stejné id: první vyhrává."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in cluster.read_scenarios(cfg.namespace, cfg.scenarios_configmap):
        try:
            s, _ = normalize(raw, cfg)
        except ScenarioError as exc:
            raise ClientError(f"Scénář {raw.get('id') if isinstance(raw, dict) else '?'}: {exc}") from None
        if s["id"] in seen:
            raise ClientError(f"Scénář {s['id']} je v {cfg.namespace}/{cfg.scenarios_configmap} dvakrát.")
        seen.add(s["id"])
        out.append(s)
    for ns in allowed_namespaces(cfg, cluster.namespaces()):
        for cm_name, items in cluster.list_scenario_configmaps(ns):
            if ns == cfg.namespace and cm_name == cfg.scenarios_configmap:
                continue
            for raw in items:
                try:
                    s, _ = normalize(raw, cfg)
                except ScenarioError as exc:
                    log.warning("scénář v %s/%s přeskočen: %s", ns, cm_name, exc)
                    continue
                if s["id"] in seen:
                    log.warning("scénář %s v %s/%s přeskočen: id už existuje", s["id"], ns, cm_name)
                    continue
                seen.add(s["id"])
                out.append(s)
    return out


def validate_scenarios(items: list[dict[str, Any]], cfg: Config | None = None) -> list[dict[str, Any]]:
    """Tvar všech scénářů (bez clusteru). Kompatibilita se spec 60: chyba = ClientError."""
    cfg = cfg or Config.from_env()
    out = []
    for raw in items:
        try:
            out.append(normalize(raw, cfg)[0])
        except ScenarioError as exc:
            raise ClientError(f"Scénář {raw.get('id') if isinstance(raw, dict) else '?'}: {exc}") from None
    return out
