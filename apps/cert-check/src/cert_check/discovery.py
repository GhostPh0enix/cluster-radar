"""Targets from Ingress, Gateway and HTTPRoute (spec 20, "Zdroj cílů"). Pure functions over API dicts."""

import logging
from dataclasses import dataclass

log = logging.getLogger("cert_check")

GW_GROUP = "gateway.networking.k8s.io"


@dataclass(frozen=True)
class Target:
    kind: str  # Ingress | Gateway
    namespace: str
    name: str
    host: str
    secret_namespace: str
    secret_name: str

    def as_contract(self) -> dict:
        return {"kind": self.kind, "namespace": self.namespace, "name": self.name, "host": self.host}

    @property
    def secret_ref(self) -> str:
        return f"{self.secret_namespace}/{self.secret_name}"


def _meta(obj: dict) -> tuple[str, str]:
    m = obj.get("metadata") or {}
    return m.get("namespace") or "default", m.get("name") or ""


def _host(h: str) -> str:
    return h.strip().lower().rstrip(".")


def from_ingresses(items: list[dict]) -> list[Target]:
    out = []
    for ing in items:
        ns, name = _meta(ing)
        for tls in (ing.get("spec") or {}).get("tls") or []:
            secret = tls.get("secretName")
            if not secret:
                log.info("ingress tls without secretName skipped", extra={"fields": {"ingress": f"{ns}/{name}"}})
                continue
            for h in tls.get("hosts") or []:
                if h:
                    out.append(Target("Ingress", ns, name, _host(h), ns, secret))
    return out


def _route_attaches(route: dict, gw_ns: str, gw_name: str, listener: dict) -> bool:
    r_ns, _ = _meta(route)
    for ref in (route.get("spec") or {}).get("parentRefs") or []:
        if ref.get("group", GW_GROUP) != GW_GROUP or ref.get("kind", "Gateway") != "Gateway":
            continue
        if ref.get("name") != gw_name or ref.get("namespace", r_ns) != gw_ns:
            continue
        if ref.get("sectionName") not in (None, listener.get("name")):
            continue
        if ref.get("port") not in (None, listener.get("port")):
            continue
        return True
    return False


def from_gateways(gateways: list[dict], routes: list[dict]) -> list[Target]:
    out = []
    for gw in gateways:
        ns, name = _meta(gw)
        for lst in (gw.get("spec") or {}).get("listeners") or []:
            if lst.get("protocol") != "HTTPS":
                continue
            tls = lst.get("tls") or {}
            if tls.get("mode", "Terminate") != "Terminate":
                continue  # Passthrough: the cert is not in a Secret we can see
            refs = [
                r for r in tls.get("certificateRefs") or []
                if r.get("kind", "Secret") == "Secret" and r.get("group", "") in ("", "core") and r.get("name")
            ]
            if not refs:
                continue
            if lst.get("hostname"):
                hosts = [lst["hostname"]]
            else:
                hosts = [
                    h for rt in routes if _route_attaches(rt, ns, name, lst)
                    for h in (rt.get("spec") or {}).get("hostnames") or []
                ]
                if not hosts:
                    log.info("https listener without hostname and without attached HTTPRoute hostnames",
                             extra={"fields": {"gateway": f"{ns}/{name}", "listener": lst.get("name")}})
            for h in hosts:
                for r in refs:
                    out.append(Target("Gateway", ns, name, _host(h), r.get("namespace") or ns, r["name"]))
    return out


def dedupe(targets: list[Target]) -> list[Target]:
    """1 host + Secret = 1 target. Keeps the first occurrence."""
    seen, out = set(), []
    for t in targets:
        key = (t.host, t.secret_namespace, t.secret_name)
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def discover(kube, namespace: str | None = None) -> list[Target]:
    """Ingresses and Gateways in `namespace` (all if None). HTTPRoutes are read from all namespaces,
    because a route in another namespace may attach to the Gateway."""
    ingresses = kube.list_ingresses(namespace)
    gateways = kube.list_gateway_api("gateways", namespace)
    routes = kube.list_gateway_api("httproutes", None) if gateways else []
    return dedupe(from_ingresses(ingresses) + from_gateways(gateways, routes))
