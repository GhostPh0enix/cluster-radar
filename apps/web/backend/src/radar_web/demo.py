"""Ukázková data pro RADAR_DEMO=1: UI jde vyvíjet a předvádět bez clusteru.

Názvy služeb a domén podle demo prostředí (spec 32, e-shop Pražírna). Měřicí sada (scn-NN, spec 31) zůstává
jen u měření agenta.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

STEP_DELAY_S = 0.8  # průběžné kroky agenta v demo chatu (testy zkracují)

LB_IP = "78.128.235.166"
GATEWAY = ("Gateway", "envoy-gateway-system", "radar")
LE_ISSUER = "CN=R11,O=Let's Encrypt,C=US"
CA_ISSUER = "CN=Pražírna interní CA,O=Pražírna"
CHECKS = ["secret_present", "secret_validity", "dns_resolve", "tls_match", "http_reachable", "alert_present"]


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _cz_date(dt: datetime) -> str:
    return f"{dt.day}. {dt.month}. {dt.year}"


def certificate(host: str, san: list[str], days_left: int, *, issuer: str = LE_ISSUER, total: int = 90,
                source: str = "server") -> dict[str, Any]:
    """Veřejná data certifikátu jako cert-check (spec 21). Žádný PEM ani klíč."""
    digest = hashlib.sha256(f"{host}|{issuer}|{','.join(san)}".encode()).hexdigest()
    not_after = _now() + timedelta(days=days_left)
    return {
        "subject": f"CN={san[0]}",
        "issuer": issuer,
        "san": san,
        "not_before": _iso(not_after - timedelta(days=total)),
        "not_after": _iso(not_after),
        "days_left": days_left,
        "serial": digest[:32],
        "sha256": digest,
        "self_signed": issuer == CA_ISSUER,
        "source": source,
    }


# --------------------------------------------------------------------------- certifikáty (spec 32, C00–C07)

OK = {
    "secret_present": ("pass", "Secret {secret} existuje (kubernetes.io/tls)."),
    "secret_validity": ("pass", "Certifikát platí ještě {days} dní, host je v SAN."),
    "dns_resolve": ("pass", "{host} → " + LB_IP),
    "tls_match": ("pass", "Server vrací stejný certifikát jako Secret."),
    "http_reachable": ("pass", "HTTP 200 za 84 ms."),
    "alert_present": ("pass", "Alert ClusterRadarCertExpiring existuje a host má data."),
}
SKIP = "Nespuštěno, předchozí kontrola selhala."


def _expiry_message() -> str:
    return f"Certifikát vyprší za 10 dní ({_cz_date(_now() + timedelta(days=10))})."


DEMO_HOSTS: list[dict[str, Any]] = [
    {"host": "shop.gphoenix.eu", "target": GATEWAY, "secret": "shop-gphoenix-eu-tls",
     "cert": lambda: certificate("shop.gphoenix.eu", ["shop.gphoenix.eu"], 79), "checks": {}},
    {"host": "status.gphoenix.eu", "target": GATEWAY, "secret": "status-tls",
     "cert": lambda: certificate("status.gphoenix.eu", ["status.gphoenix.eu"], 10, issuer=CA_ISSUER, total=40),
     "checks": {"secret_validity": ("warn", None)}},
    {"host": "legacy.gphoenix.eu", "target": GATEWAY, "secret": "legacy-tls",
     "cert": lambda: certificate("legacy.gphoenix.eu", ["legacy.gphoenix.eu"], -2, issuer=CA_ISSUER, total=30,
                                 source="secret"),
     "checks": {
         "secret_validity": ("fail", "Certifikát vypršel před 2 dny."),
         "tls_match": ("fail", "TLS handshake selhal: listener https-legacy má ResolvedRefs=False (vypršený certifikát)."),
         "http_reachable": ("fail", "Spojení selhalo: TLS handshake."),
     }},
    {"host": "pay.gphoenix.eu", "target": GATEWAY, "secret": "payments-gphoenix-eu-tls",
     "cert": lambda: certificate("pay.gphoenix.eu", ["payments.gphoenix.eu"], 71),
     "checks": {"secret_validity": ("fail", "Host pay.gphoenix.eu není v SAN certifikátu (SAN: payments.gphoenix.eu).")}},
    {"host": "logs.gphoenix.eu", "target": ("Ingress", "logging", "loki-ingest"), "secret": "logs-tls",
     "cert": lambda: certificate("logs.gphoenix.eu", ["logs.gphoenix.eu"], 64),
     "checks": {"tls_match": ("fail", "Server vrací jiný certifikát (CN=shop.gphoenix.eu), než je v Secretu logs-tls.")}},
    {"host": "api.gphoenix.eu", "target": GATEWAY, "secret": "api-gphoenix-eu-tls",
     "cert": lambda: certificate("api.gphoenix.eu", ["api.gphoenix.eu"], 83),
     "checks": {"http_reachable": ("fail", "HTTP 503 Service Unavailable (HTTPRoute api → shop/inventory bez endpointů).")}},
    {"host": "admin.gphoenix.eu", "target": ("Ingress", "shop", "admin"), "secret": "admin-tls",
     "cert": lambda: None,
     "checks": {
         "secret_present": ("fail", "Secret admin-tls v namespace shop neexistuje."),
         "secret_validity": ("skip", SKIP),
         "tls_match": ("skip", SKIP),
         "http_reachable": ("fail", "Spojení selhalo: connection reset (host nemá listener)."),
         "alert_present": ("warn", "Bez certifikátu nejde ověřit alert pro tento host."),
     }},
    {"host": "metrics.prazirna.internal", "target": ("Ingress", "monitoring", "prometheus-internal"),
     "secret": "metrics-internal-tls",
     "cert": lambda: certificate("metrics.prazirna.internal", ["metrics.prazirna.internal"], 52, source="secret"),
     "checks": {
         "dns_resolve": ("fail", "metrics.prazirna.internal: NXDOMAIN (záznam neexistuje)."),
         "tls_match": ("skip", SKIP),
         "http_reachable": ("skip", SKIP),
     }},
]
BY_HOST = {h["host"]: h for h in DEMO_HOSTS}
SOURCE = {"secret_present": "k8s", "secret_validity": "k8s", "dns_resolve": "dns", "tls_match": "tls",
          "http_reachable": "http", "alert_present": "prometheus"}


def _finding(target: dict[str, Any], check: str, status: str, message: str) -> dict[str, Any]:
    return {
        "module": "cert-check", "check": check, "status": status, "confidence": "high", "target": target,
        "message": message,
        "evidence": [{"source": SOURCE[check], "query": f"{check} {target['host']}", "result": "ukázková data (RADAR_DEMO=1)"}],
    }


def demo_host_run(host: str) -> dict[str, Any]:
    """Výsledek pro jeden host: z demo prostředí, nebo síťové kontroly hostu mimo cluster (jako check-host)."""
    spec = BY_HOST.get(host)
    if spec:
        kind, ns, name = spec["target"]
        target = {"kind": kind, "namespace": ns, "name": name, "host": host}
        cert = spec["cert"]()
        findings = []
        for check in CHECKS:
            status, message = spec["checks"].get(check) or OK[check]
            if message is None:
                message = _expiry_message()
            message = message.format(secret=spec["secret"], days=(cert or {}).get("days_left"), host=host)
            findings.append(_finding(target, check, status, message))
        return {"findings": findings, "certificate": cert}
    # Host mimo cluster: jen síťové kontroly, Secret a alert = skip (spec 21).
    target = {"kind": "Host", "namespace": None, "name": None, "host": host}
    no_dns = host.endswith((".invalid", ".test", ".local", ".example"))
    cert = None if no_dns else certificate(host, [host], 61)
    rows = [
        ("secret_present", "skip", "Host není v clusteru, Secret se nekontroluje."),
        ("secret_validity", "skip", "Certifikát nejde ověřit, host se nepřeloží.") if no_dns
        else ("secret_validity", "pass", "Certifikát serveru platí ještě 61 dní, host je v SAN."),
        ("dns_resolve", "fail" if no_dns else "pass", f"{host}: NXDOMAIN" if no_dns else f"{host} → 93.184.215.14"),
        ("tls_match", "skip" if no_dns else "pass", SKIP if no_dns else "Server vrací platný certifikát pro host."),
        ("http_reachable", "skip" if no_dns else "pass", SKIP if no_dns else "HTTP 200 za 132 ms."),
        ("alert_present", "skip", "Host není v clusteru, alert se nekontroluje."),
    ]
    return {"findings": [_finding(target, c, st, m) for c, st, m in rows], "certificate": cert}


def cert_targets() -> list[dict[str, Any]]:
    """Co cert-check najde v clusteru (`GET /api/v1/targets`)."""
    out = []
    for h in DEMO_HOSTS:
        kind, ns, name = h["target"]
        out.append({"kind": kind, "namespace": ns, "name": name, "host": h["host"]})
    return out


def cert_check_watched(watched: list[dict[str, Any]]) -> dict[str, Any]:
    from .certs import merge_runs  # certs importuje demo

    started = _now()
    time.sleep(min(2.0, STEP_DELAY_S * 2))
    run = merge_runs(watched, None, {w["host"]: demo_host_run(w["host"]) for w in watched}, {})
    run.update(run_id=str(uuid.uuid4()), module="cert-check", started_at=_iso(started),
               finished_at=_iso(started + timedelta(seconds=3)))
    return run


def cert_check_run() -> dict[str, Any]:
    """Běh přes všechny hosty demo prostředí (seed historie)."""
    return cert_check_watched([{"host": h["host"], "port": 443} for h in DEMO_HOSTS])


# --------------------------------------------------------------------------- agent (spec 42, demo odpovědi)

def _step(tool: str, observation: str) -> dict[str, str]:
    return {"tool": tool, "observation": observation}


def _case(topic: str, subject: dict, rc: str | None, summary: str, reco: str | None, steps: list, evidence: list,
          answer: str | None = None, confidence: str = "high") -> dict[str, Any]:
    return {"topic": topic, "subject": subject, "root_cause": rc, "confidence": confidence, "summary": summary,
            "steps": steps, "evidence": evidence, "recommendation": reco, "answer": answer or summary}


def _metrics(ns: str, name: str, rc: str, summary: str, reco: str, steps: list, evidence: list,
             answer: str | None = None) -> dict[str, Any]:
    return _case("metrics", {"namespace": ns, "name": name}, rc, summary, reco, steps, evidence, answer)


def _cert(host: str, rc: str, summary: str, reco: str, steps: list, evidence: list,
          answer: str | None = None) -> dict[str, Any]:
    return _case("certificates", {"host": host}, rc, summary, reco, steps, evidence, answer)


def _sc(svc: str, result: str) -> dict[str, str]:
    return _step("scrape_check", f"{svc}: {result}")


SERVICES: dict[str, dict[str, Any]] = {
    "checkout": _metrics(
        "checkout", "checkout", "network_policy_drop",
        "NetworkPolicy allow-from-shop pouští do namespace checkout jen provoz z namespace shop, scrape z Promethea zahazuje.",
        "Přidat do NetworkPolicy allow-from-shop ingress z namespace monitoring na port 9898.",
        [
            _sc("checkout/checkout", "Service, endpointy, ServiceMonitor i výběr Prometheem v pořádku, target je down (context deadline exceeded)"),
            _step("prometheus_query_tool", 'up{namespace="checkout"} = 0 posledních 47 min'),
            _step("hubble_drops", "12× DROPPED, POLICY_DENIED: monitoring/prometheus-kps-0 → checkout/checkout:9898"),
            _step("k8s_get_resources", "NetworkPolicy allow-from-shop: ingress jen z namespace shop"),
        ],
        [
            {"source": "hubble", "query": "drops monitoring → checkout:9898", "result": "12× DROPPED (POLICY_DENIED)"},
            {"source": "k8s", "query": "networkpolicy allow-from-shop -n checkout", "result": "from: namespace shop"},
            {"source": "prometheus", "query": 'up{namespace="checkout"}', "result": "0"},
        ],
        answer="Metriky z checkout nechodí, protože síť zahazuje scrape z Promethea. Konfigurace sběru je v pořádku, "
               "target je ale down s timeoutem a Hubble ukazuje 12 zahozených paketů z namespace monitoring s důvodem "
               "POLICY_DENIED. Pouští je jen NetworkPolicy allow-from-shop, která povoluje jen namespace shop.",
    ),
    "payments": _metrics(
        "payments", "payments", "kyverno_policy",
        "Default-deny NetworkPolicy v payments vygenerovala Kyverno politika pci-default-deny (namespace má compliance: pci).",
        "Do politiky pci-default-deny přidat výjimku pro ingress z namespace monitoring. Ruční úpravu NetworkPolicy Kyverno přepíše.",
        [
            _sc("payments/payments", "target je down (context deadline exceeded)"),
            _step("hubble_drops", "8× DROPPED, POLICY_DENIED: monitoring/prometheus-kps-0 → payments/payments:9898"),
            _step("k8s_get_resources", "NetworkPolicy default-deny v payments, label generate.kyverno.io/policy-name=pci-default-deny"),
            _step("k8s_get_resources", "Namespace payments má label compliance: pci"),
            _step("k8s_get_resource_yaml", "GeneratingPolicy pci-default-deny: pro namespace s compliance=pci vytvoří default-deny"),
        ],
        [
            {"source": "hubble", "query": "drops monitoring → payments:9898", "result": "8× DROPPED (POLICY_DENIED)"},
            {"source": "k8s", "query": "networkpolicy default-deny -n payments", "result": "generate.kyverno.io/policy-name: pci-default-deny"},
        ],
        answer="Vypadá to jako běžná NetworkPolicy, ale tu v namespace payments nikdo ručně nevytvořil. Vygenerovala ji "
               "Kyverno politika pci-default-deny pro namespace s labelem compliance: pci a zahazuje i scrape z Promethea. "
               "Oprava patří do politiky, jinak ji Kyverno vrátí.",
    ),
    "storefront": _metrics(
        "shop", "storefront", "no_problem", "Metriky ze shop/storefront chodí, target je up a série jsou aktuální.",
        "Není co opravovat.",
        [_sc("shop/storefront", "všech 8 kontrol prošlo"),
         _step("prometheus_query_tool", 'up{namespace="shop",service="storefront"} = 1')],
        [{"source": "prometheus", "query": 'up{service="storefront"}', "result": "1"}],
    ),
    "catalog": _metrics(
        "shop", "catalog", "no_scrape_config", "Pro shop/catalog neexistuje ServiceMonitor ani PodMonitor, Prometheus o službě neví.",
        "Vytvořit ServiceMonitor pro catalog s labelem release: kps.",
        [_sc("shop/catalog", "SC3 scrape_config_present: žádný monitor nevybírá Service catalog"),
         _step("k8s_get_resources", "servicemonitors -n shop: storefront, reviews, cart, recommendations, inventory (catalog chybí)")],
        [{"source": "k8s", "query": "servicemonitors -n shop", "result": "bez catalog"}],
    ),
    "reviews": _metrics(
        "shop", "reviews", "monitor_selector_mismatch", "ServiceMonitor reviews hledá label app: review, Service má app: reviews.",
        "Opravit selector v ServiceMonitoru reviews na app: reviews.",
        [_sc("shop/reviews", "SC3: monitor reviews existuje, ale nevybere žádnou Service"),
         _step("k8s_get_resource_yaml", "ServiceMonitor reviews: selector.matchLabels app: review"),
         _step("k8s_get_resources", "Service reviews: label app: reviews")],
        [{"source": "k8s", "query": "servicemonitor reviews -n shop", "result": "matchLabels: app=review"}],
    ),
    "cart": _metrics(
        "shop", "cart", "monitor_port_mismatch", "ServiceMonitor cart scrapuje port metrics, Service cart má jen port http.",
        "V ServiceMonitoru cart změnit port na http.",
        [_sc("shop/cart", "SC4 scrape_port_match: port metrics v Service neexistuje"),
         _step("k8s_get_resource_yaml", "Service cart: ports [http 9898]")],
        [{"source": "k8s", "query": "service cart -n shop", "result": "ports: http"}],
    ),
    "mailer": _metrics(
        "notifications", "mailer", "monitor_not_selected_by_prometheus",
        "ServiceMonitor mailer nemá label release: kps, Prometheus ho nevybere.",
        "Přidat ServiceMonitoru mailer label release: kps.",
        [_sc("notifications/mailer", "SC5 selected_by_prometheus: monitor nesplňuje serviceMonitorSelector"),
         _step("k8s_get_resource_yaml", "Prometheus kps: serviceMonitorSelector release=kps")],
        [{"source": "k8s", "query": "servicemonitor mailer -n notifications", "result": "labels: app=mailer"}],
    ),
    "search-api": _metrics(
        "search", "search-api", "wrong_metrics_path", "Monitor search-api scrapuje /metric, aplikace vrací metriky na /metrics.",
        "Opravit path v ServiceMonitoru search-api na /metrics.",
        [_sc("search/search-api", "SC7 target_healthy: server returned HTTP status 404 Not Found"),
         _step("k8s_get_resource_yaml", "ServiceMonitor search-api: path /metric")],
        [{"source": "prometheus", "query": "targets search-api", "result": "lastError: 404 Not Found"}],
    ),
    "indexer": _metrics(
        "search", "indexer", "app_not_exposing_metrics", "Monitor míří na port 9797, kde indexer nic neposlouchá.",
        "Spustit indexer s metrikami na 9797 (--port-metrics), nebo scrapovat port http.",
        [_sc("search/indexer", "SC7 target_healthy: dial tcp :9797: connection refused"),
         _step("hubble_flows", "monitoring → search/indexer:9797 FORWARDED, odpověď RST")],
        [{"source": "prometheus", "query": "targets indexer", "result": "connection refused"}],
    ),
    "recommendations": _metrics(
        "shop", "recommendations", "scrape_timeout", "/metrics v recommendations odpovídá za 12 s, scrapeTimeout je 10 s.",
        "Zvýšit scrapeTimeout (a interval) v ServiceMonitoru, nebo zrychlit /metrics.",
        [_sc("shop/recommendations", "SC7 target_healthy: context deadline exceeded"),
         _step("hubble_flows", "monitoring → shop/recommendations:9898 FORWARDED, síť je v pořádku"),
         _step("prometheus_query_tool", 'scrape_duration_seconds{service="recommendations"} = 10.0 (limit)')],
        [{"source": "hubble", "query": "flows monitoring → recommendations", "result": "FORWARDED"}],
    ),
    "inventory": _metrics(
        "shop", "inventory", "no_endpoints",
        "Service inventory má selector app: inventory-v2, žádný pod ho nemá, endpointy jsou prázdné.",
        "Opravit selector Service inventory na app: inventory.",
        [_sc("shop/inventory", "SC2 endpoints_ready: Service nemá ready adresu"),
         _step("k8s_get_resources", "EndpointSlice inventory: endpoints []"),
         _step("k8s_get_resources", "Pody inventory mají label app: inventory")],
        [{"source": "k8s", "query": "endpointslices -n shop -l kubernetes.io/service-name=inventory", "result": "[]"}],
    ),
}


def _hosts_kb() -> dict[str, dict[str, Any]]:
    status_date = _cz_date(_now() + timedelta(days=10))
    gw = "Gateway envoy-gateway-system/radar"
    return {
        "pay.gphoenix.eu": _cert(
            "pay.gphoenix.eu", "san_mismatch",
            "Certifikát na pay.gphoenix.eu je vystavený pro payments.gphoenix.eu, prohlížeč hlásí nesoulad jména.",
            "Do Certificate přidat dnsNames pay.gphoenix.eu, cert-manager vystaví nový certifikát.",
            [_step("cert_check_host", "DNS ok (78.128.235.166), TLS: certifikát CN=payments.gphoenix.eu, pay.gphoenix.eu není v SAN"),
             _step("cert_list_targets", f"pay.gphoenix.eu: {gw}, listener https-pay"),
             _step("k8s_get_resource_yaml", "Certificate payments-gphoenix-eu: dnsNames [payments.gphoenix.eu]")],
            [{"source": "tls", "query": "handshake pay.gphoenix.eu:443", "result": "SAN: payments.gphoenix.eu"},
             {"source": "k8s", "query": "certificate payments-gphoenix-eu", "result": "dnsNames: [payments.gphoenix.eu]"}],
            answer="SSL chyba je nesoulad jména. Server na pay.gphoenix.eu vrací platný certifikát od Let's Encrypt, "
                   "ale vystavený jen pro payments.gphoenix.eu. Certificate v clusteru má v dnsNames jen tuto doménu.",
        ),
        "status.gphoenix.eu": _cert(
            "status.gphoenix.eu", "cert_expiring",
            f"Certifikát status.gphoenix.eu vyprší za 10 dní ({status_date}). Je z interní CA, obnovu nic nehlídá.",
            "Vystavit certifikát přes cert-manager (ClusterIssuer letsencrypt), pak se obnoví sám.",
            [_step("cert_check_host", f"certifikát CN=status.gphoenix.eu od Pražírna interní CA, platí do {status_date} (10 dní)"),
             _step("k8s_get_resource_yaml", "listener https-status: certificateRefs status-tls, žádný Certificate z cert-manageru")],
            [{"source": "tls", "query": "handshake status.gphoenix.eu:443", "result": "days_left=10"}],
            answer=f"Certifikát status.gphoenix.eu vyprší za 10 dní, {status_date}. Je vystavený interní CA a Secret "
                   "status-tls nespravuje cert-manager, takže se sám neobnoví.",
        ),
        "logs.gphoenix.eu": _cert(
            "logs.gphoenix.eu", "served_cert_mismatch",
            "Secret v Ingressu loki-ingest je platný, ale na logs.gphoenix.eu odpovídá Gateway s certifikátem pro shop.gphoenix.eu.",
            "Přidat listener Gateway pro logs.gphoenix.eu s certifikátem logs-tls, nebo Ingress nahradit HTTPRoute.",
            [_step("cert_check_host", "Ingress logging/loki-ingest: Secret platí, host v SAN; server vrací certifikát CN=shop.gphoenix.eu (logs není v SAN)"),
             _step("cert_list_targets", f"logs.gphoenix.eu je v Ingress logging/loki-ingest i v {gw}"),
             _step("k8s_get_resource_yaml", "Ingress loki-ingest: tls.secretName logs-tls, provoz na 78.128.235.166 obsluhuje Gateway radar")],
            [{"source": "tls", "query": "handshake logs.gphoenix.eu:443", "result": "CN=shop.gphoenix.eu, SAN shop.gphoenix.eu, sha256 se liší od Secretu"},
             {"source": "cert-check", "query": "check-host logs.gphoenix.eu", "result": "tls_match: fail"}],
            answer="Certifikát v Secretu je v pořádku a stejně to nefunguje. Ingress loki-ingest odkazuje na platný "
                   "logs-tls, ale provoz na logs.gphoenix.eu obsluhuje Gateway radar a ta vrací certifikát "
                   "pro shop.gphoenix.eu. Loki proto v logu hlásí x509.",
        ),
        "legacy.gphoenix.eu": _cert(
            "legacy.gphoenix.eu", "cert_expired", "Certifikát legacy.gphoenix.eu vypršel před 2 dny, Envoy listener odmítl.",
            "Obnovit certifikát v Secretu legacy-tls, nejlépe přes cert-manager.",
            [_step("cert_check_host", "TLS handshake selhal, certifikát legacy-tls vypršel před 2 dny"),
             _step("k8s_get_resource_yaml", "Gateway radar, listener https-legacy: ResolvedRefs=False (InvalidCertificateRef)")],
            [{"source": "k8s", "query": "gateway radar status.listeners", "result": "https-legacy ResolvedRefs=False"}],
        ),
        "api.gphoenix.eu": _cert(
            "api.gphoenix.eu", "backend_unavailable",
            "Certifikát api.gphoenix.eu je v pořádku, ale backend shop/inventory nemá endpointy (HTTP 503).",
            "Opravit selector Service inventory (app: inventory), certifikát řešit netřeba.",
            [_step("cert_check_host", "TLS v pořádku (Let's Encrypt, 83 dní), HTTP 503"),
             _step("k8s_get_resources", "HTTPRoute api → shop/inventory, EndpointSlice prázdný")],
            [{"source": "http", "query": "GET https://api.gphoenix.eu/", "result": "503"}],
        ),
        "admin.gphoenix.eu": _cert(
            "admin.gphoenix.eu", "secret_missing", "Ingress admin odkazuje na Secret admin-tls, který neexistuje.",
            "Vytvořit Certificate admin-tls (cert-manager) nebo opravit secretName v Ingressu.",
            [_step("cert_check_host", "Secret admin-tls chybí, spojení resetováno"),
             _step("k8s_get_events", "cert-manager: žádný Certificate pro admin-tls")],
            [{"source": "cert-check", "query": "check-host admin.gphoenix.eu", "result": "secret_present: fail"}],
        ),
        "metrics.prazirna.internal": _cert(
            "metrics.prazirna.internal", "dns_unresolvable", "metrics.prazirna.internal nemá DNS záznam (NXDOMAIN).",
            "Přidat A záznam na 78.128.235.166, nebo host z Ingressu odebrat.",
            [_step("cert_check_host", "DNS: NXDOMAIN, další kontroly přeskočeny")],
            [{"source": "dns", "query": "A metrics.prazirna.internal", "result": "NXDOMAIN"}],
        ),
        "shop.gphoenix.eu": _cert(
            "shop.gphoenix.eu", "no_problem", "shop.gphoenix.eu je v pořádku: Let's Encrypt, 79 dní, HTTP 200.",
            "Není co opravovat.",
            [_step("cert_check_host", "DNS, TLS, platnost i HTTP v pořádku")],
            [{"source": "tls", "query": "handshake shop.gphoenix.eu:443", "result": "days_left=79"}],
        ),
    }


GENERAL_RESOLVED_REFS = _case(
    "general", {}, None,
    "ResolvedRefs=False znamená, že listener odkazuje na něco, co Gateway nemůže použít.",
    "Zkontrolovat certificateRefs listeneru: Secret existuje, je typu kubernetes.io/tls a certifikát platí.",
    [_step("k8s_get_resource_yaml", "Gateway radar: listener https-legacy ResolvedRefs=False, reason InvalidCertificateRef")],
    [{"source": "k8s", "query": "gateway radar status.listeners", "result": "https-legacy: InvalidCertificateRef"}],
    answer="ResolvedRefs=False u listeneru Gateway znamená, že se nepodařilo vyřešit odkaz, typicky certificateRefs na "
           "Secret s certifikátem. Důvod je v reason: InvalidCertificateRef (Secret chybí, má špatný typ, nebo "
           "certifikát vypršel), RefNotPermitted (Secret je v jiném namespace bez ReferenceGrant). Listener pak "
           "neobsluhuje provoz. V clusteru to teď platí pro https-legacy kvůli vypršenému certifikátu.",
)

CHAOS = {
    "missing": _case(
        "chaos", {"namespace": "scn-chaos", "name": "podinfo"}, "alert_missing_rule",
        "Na saturaci CPU neexistuje žádné pravidlo alertu, proto při K4 nic nepřišlo.",
        "Přidat pravidlo na využití CPU vůči limitu, např. > 90 % po dobu 2 min.",
        [_step("k8s_get_resources", "PrometheusRule: TargetDown, CertExpiring, žádné pravidlo na CPU"),
         _step("prometheus_query_tool", 'ALERTS{alertname=~".*Cpu.*"} během běhu K4: prázdné')],
        [{"source": "prometheus", "query": "ALERTS během K4", "result": "žádný alert"}],
        answer="Alert nepřišel, protože na saturaci CPU nemáte pravidlo. Porucha se projevila (CPU 100 %), ale "
               "v PrometheusRule je jen TargetDown a expirace certifikátů. Tohle je slepé místo alertingu.",
    ),
    "ok": _case(
        "chaos", {"namespace": "scn-chaos", "name": "podinfo"}, "alert_ok",
        "Pravidlo ClusterRadarChaosTargetDown existuje a při pádu podinfo firuje.",
        "Nic, pád aplikace pokrývá alert TargetDown. Test K1 jde opakovat.",
        [_step("k8s_get_resources", "PrometheusRule chaos-target-down: up == 0 po dobu 1 min"),
         _step("prometheus_query_tool", 'ALERTS{alertname="ClusterRadarChaosTargetDown"} firing při posledním K1')],
        [{"source": "prometheus", "query": "ALERTS ClusterRadarChaosTargetDown", "result": "firing"}],
        answer="Pád aplikace si všimneme. Pravidlo ClusterRadarChaosTargetDown hlídá up == 0 a při posledním testu K1 "
               "alert přišel přibližně za 74 s.",
    ),
}

# Návrhy testů řízené poruchy (spec 61): scénář schéma v2 bez id, `source: agent`. Builtin D1–D3 v demo
# chaos-check jsou tytéž scénáře (chaos.DEMO_SCENARIOS).
CHAOS_PROPOSALS: dict[str, dict[str, Any]] = {
    "storefront": {
        "title": "Výpadek storefront",
        "description": "PodChaos pod-failure na shop/storefront. PrazirnaServiceDown má přijít do 3 min.",
        "kind": "PodChaos", "duration": "2m",
        "target": {"namespace": "shop", "services": ["storefront"], "node": None},
        "spec": {"action": "pod-failure", "mode": "all"},
        "expected_alert": "PrazirnaServiceDown",
        "expected_alert_labels": {"namespace": "shop", "service": "storefront"},
        "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "pass", "source": "agent",
    },
    "node": {
        "title": "Výpadek workeru se službami orders",
        "description": "Simulovaný výpadek nodu: cordon workeru s nejvíc pody orders a pod-failure všech podů "
                       "z povolených namespace na něm.",
        "kind": "NodeFailure", "duration": "3m",
        "target": {"namespace": "orders", "services": ["orders-api", "order-worker"], "node": "auto"},
        "expected_alert": "PrazirnaServiceDown",
        "expected_alert_labels": {"namespace": "orders"},
        "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "pass", "source": "agent",
    },
    "cpu": {
        "title": "Přetížené CPU orders-api",
        "description": "StressChaos CPU 100 % na orders-api. Na saturaci CPU pravidlo není (slepé místo).",
        "kind": "StressChaos", "duration": "3m",
        "target": {"namespace": "orders", "services": ["orders-api"], "node": None},
        "spec": {"mode": "all", "stressors": {"cpu": {"workers": 2, "load": 100}}},
        "expected_alert": "PrazirnaCpuSaturated",
        "expected_alert_labels": {"namespace": "orders", "service": "orders-api"},
        "alert_timeout_s": 180, "recovery_timeout_s": 300, "expected_result": "fail", "source": "agent",
    },
}

_NS_STEP = _step("k8s_get_resources", "namespaces -l cluster-radar/chaos=allowed: shop, orders")
_RULE_STEP = _step("k8s_get_resources", "PrometheusRule prazirna-alerts: PrazirnaServiceDown (namespace shop|orders, "
                                       "for 30s), žádné pravidlo na CPU")


def _proposal(key: str, subject: dict, summary: str, reco: str, steps: list, answer: str) -> dict[str, Any]:
    case = _case("chaos", subject, "chaos_proposal", summary, reco, [_NS_STEP, *steps, _RULE_STEP],
                 [{"source": "k8s", "query": "prometheusrule prazirna-alerts -n monitoring",
                   "result": "PrazirnaServiceDown; CPU bez pravidla"}], answer)
    return {**case, "chaos_proposal": CHAOS_PROPOSALS[key]}


PROPOSAL_CASES = {
    "storefront": _proposal(
        "storefront", {"namespace": "shop", "name": "storefront"},
        "Test: 2 min výpadek shop/storefront, PrazirnaServiceDown má přijít.",
        "Uložte nebo spusťte test. Agent sám nic nespouští.",
        [_step("k8s_get_resources", "services -n shop: storefront (selector app=storefront, 2 pody)")],
        "Navrhuji test: na 2 minuty shodím pody storefront v namespace shop (PodChaos pod-failure). Pravidlo "
        "PrazirnaServiceDown hlídá deployment bez dostupných replik i up == 0, alert by měl přijít do 3 minut. "
        "Test sám nespouštím, uložte ho nebo spusťte.",
    ),
    "node": _proposal(
        "node", {"namespace": "orders", "name": "orders-api"},
        "Test: simulovaný výpadek workeru s nejvíc pody orders na 3 min, PrazirnaServiceDown má přijít.",
        "Uložte nebo spusťte test. Node se po testu sám uncordonuje.",
        [_step("k8s_get_resources", "nodes: kube-worker-1..3 Ready, kube-cp-1 je control-plane (vynechán)"),
         _step("k8s_get_resources", "pods -n orders -o wide: orders-api 2× a order-worker na kube-worker-2")],
        "Navrhuji simulovaný výpadek workeru: node s nejvíc pody služeb orders (auto, teď kube-worker-2) na "
        "3 minuty cordon a pody z povolených namespace na něm shodím. Skutečné vypnutí VM to není. Na nodu běží "
        "všechny repliky orders-api, takže PrazirnaServiceDown by měl přijít.",
    ),
    "cpu": _proposal(
        "cpu", {"namespace": "orders", "name": "orders-api"},
        "Test: 3 min CPU 100 % na orders-api. Pravidlo na CPU není, čekáme slepé místo.",
        "Po testu přidat pravidlo na využití CPU vůči limitu (např. > 90 % po dobu 2 min).",
        [_step("k8s_get_resources", "services -n orders: orders-api (2 pody), order-worker")],
        "Na saturaci CPU v clusteru žádné pravidlo není. Navrhuji StressChaos na orders-api na 3 minuty "
        "s očekávaným výsledkem slepé místo: alert PrazirnaCpuSaturated nepřijde.",
    ),
}
PROPOSAL_INTENT = re.compile(r"otestuj|otestovat|\btest\b|co když|co kdyby|vypadne|spadne|výpad|navrhni|přetíž")


def proposal_case(message: str) -> dict[str, Any] | None:
    """Demo návrh testu: záměr (otestuj, co když, vypadne…) + cíl (worker/node/uzel, CPU, storefront)."""
    low = message.lower()
    if not PROPOSAL_INTENT.search(low):
        return None
    if re.search(r"(?<!order-)worker|\bnode|\bnod[uye]?\b|uzel|uzl", low):
        return PROPOSAL_CASES["node"]
    if "cpu" in low or "procesor" in low:
        return PROPOSAL_CASES["cpu"]
    if "storefront" in low:
        return PROPOSAL_CASES["storefront"]
    return None


# Měřicí sada (spec 31): jen pro dotazy se scn-NN (Scénáře → Měřicí sada, měření).
SCN_ROOT = {
    "00": "no_problem", "01": "no_scrape_config", "02": "monitor_selector_mismatch", "03": "monitor_port_mismatch",
    "04": "monitor_not_selected_by_prometheus", "05": "wrong_metrics_path", "06": "app_not_exposing_metrics",
    "07": "network_policy_drop", "08": "kyverno_policy", "09": "scrape_timeout", "10": "no_endpoints",
}
SCN_SERVICE = {"00": "storefront", "01": "catalog", "02": "reviews", "03": "cart", "04": "mailer", "05": "search-api",
               "06": "indexer", "07": "checkout", "08": "payments", "09": "recommendations", "10": "inventory"}

FALLBACK = _case(
    "general", {}, None, "Ukázkový režim odpovídá jen na dotazy k demo prostředí.", None, [], [],
    answer="V ukázkovém režimu (RADAR_DEMO=1) odpovídám na dotazy k e-shopu Pražírna: služby (checkout, payments, "
           "catalog, …), domény *.gphoenix.eu, nebo co znamená ResolvedRefs=False. Zkuste třeba „Proč checkout "
           "nedává metriky?“.",
    confidence="low",
)


def _scn_case(nn: str) -> dict[str, Any]:
    base = SERVICES[SCN_SERVICE[nn]]
    ns = f"scn-{nn}"
    old = f"{base['subject']['namespace']}/{base['subject']['name']}"
    steps = [{"tool": s["tool"], "observation": s["observation"].replace(old, f"{ns}/podinfo")} for s in base["steps"]]
    return {**base, "subject": {"namespace": ns, "name": "podinfo"}, "steps": steps,
            "answer": f"Ukázková odpověď pro {ns}/podinfo. {base['summary']}"}


def find_case(message: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Odpověď podle klíčových slov: host, ResolvedRefs, scn-NN, služba, porucha; pak vybraný prvek z kontextu."""
    def lookup(text: str) -> dict[str, Any] | None:
        low = text.lower()
        hosts = _hosts_kb()
        for host in sorted(hosts, key=len, reverse=True):
            if re.search(rf"(?<![\w.-]){re.escape(host)}", low):
                return hosts[host]
        if "resolvedrefs" in low:
            return GENERAL_RESOLVED_REFS
        m = re.search(r"scn-(\d\d)", low)
        if m and m.group(1) in SCN_ROOT:
            return _scn_case(m.group(1))
        for name in sorted(SERVICES, key=len, reverse=True):
            if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", low):
                return SERVICES[name]
        if re.search(r"\bk4\b|cpu|nepřišel|slepé", low):
            return CHAOS["missing"]
        if re.search(r"\bk1\b|spadne|pád|alert", low):
            return CHAOS["ok"]
        return None

    case = proposal_case(message) or lookup(message)
    if case is None and context:
        selected = context.get("selected") or context.get("host") or context.get("service")
        if selected:
            case = lookup(json.dumps(selected, ensure_ascii=False))
    return case or FALLBACK


def _answer_text(case: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    diagnosis = {k: case[k] for k in ("topic", "subject", "root_cause", "confidence", "summary", "evidence",
                                      "recommendation")}
    diagnosis["steps"] = steps
    if case.get("chaos_proposal"):
        diagnosis["chaos_proposal"] = case["chaos_proposal"]
    return f"{case['answer']}\n\n```json\n{json.dumps(diagnosis, ensure_ascii=False, indent=2)}\n```"


def chat_answer(message: str, context: dict[str, Any] | None = None,
                on_steps: Callable[[list[dict[str, Any]]], None] | None = None) -> dict[str, Any]:
    """Demo odpověď agenta: kroky přibývají postupně (on_steps), na konci text + diagnóza jako spec 42."""
    from .clients import parse_diagnosis

    case = find_case(message, context)
    steps = [{"n": i + 1, **s} for i, s in enumerate(case["steps"])]
    time.sleep(STEP_DELAY_S)
    for i in range(len(steps)):
        if on_steps:
            on_steps(steps[: i + 1])
        time.sleep(STEP_DELAY_S)
    text = _answer_text(case, steps)
    return {
        "answer": text,
        "diagnosis": parse_diagnosis(text),
        "tool_calls": len(steps),
        # Čas a tokeny jako u skutečného agenta (měření 11/2026), demo běží rychleji.
        "duration_s": round(6.0 + 3.1 * len(steps), 1),
        "input_tokens": 9000 + 4200 * len(steps),
        "output_tokens": 700 + 150 * len(steps),
    }


def agent_answer(question: str) -> dict[str, Any]:
    """POST /api/investigations (scrape-investigator) v demo režimu."""
    return chat_answer(question)


ROOT_CAUSES = sorted(set(SCN_ROOT.values()))


def measure_answer(expected: str) -> dict[str, Any]:
    """Demo odpověď pro měření: většinou správná příčina, občas chyba (aby bylo co ukázat)."""
    time.sleep(0.4)
    correct = random.random() < 0.85
    rc = expected if correct else random.choice([r for r in ROOT_CAUSES if r != expected])
    tokens_in, tokens_out = random.randint(18000, 60000), random.randint(1800, 4500)
    return {
        "answer": f"Ukázková odpověď (RADAR_DEMO=1): {rc}",
        "diagnosis": {"root_cause": rc, "confidence": "high" if correct else random.choice(["medium", "high"]),
                      "summary": "Ukázková diagnóza.", "steps": []},
        "tool_calls": random.randint(5, 13),
        "duration_s": round(random.uniform(12, 36), 1),
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
    }


# --------------------------------------------------------------------------- seed

DEMO_SERVICES = [
    "shop/storefront", "shop/catalog", "shop/reviews", "shop/cart", "notifications/mailer", "search/search-api",
    "search/indexer", "checkout/checkout", "payments/payments", "shop/recommendations", "shop/inventory",
    "orders/orders-api", "orders/order-worker",
]

SEED_CHATS = [
    ("metriky", "Proč checkout nedává metriky?", {"selected": {"service": "checkout/checkout", "status": "fail"}}),
    ("certifikaty", "Proč logs.gphoenix.eu hlásí chybu certifikátu?",
     {"selected": {"host": "logs.gphoenix.eu", "status": "fail"}}),
    ("agent", "Co znamená ResolvedRefs=False u listeneru?", None),
]


def seed(db) -> None:
    """Naplní prázdnou DB profilu `ukazka`: kontrola certifikátů, sledované služby a jejich kontrola, pár chatů.

    Sledované domény se neplní: Certifikáty začínají prázdným stavem a „Nalezeno v clusteru“ (scénář videa).
    Profil `cista` (spec 52) se neplní vůbec.
    """
    from . import scrape  # scrape demo data, bez cyklu při importu

    global STEP_DELAY_S
    delay, STEP_DELAY_S = STEP_DELAY_S, 0
    try:
        run = cert_check_run()
        db.create_run(run["run_id"], "cert-check", trigger="schedule")
        db.finish_run(run["run_id"], run)

        services = scrape.parse_services("\n".join(DEMO_SERVICES))
        db.add_watched_services([(s["namespace"], s["service"]) for s in services], "manual")
        results = [scrape.service_result(s["namespace"], s["service"], scrape.demo_check(**s)) for s in services]
        run_id = str(uuid.uuid4())
        db.create_run(run_id, "scrape-check")
        db.finish_run(run_id, {
            "run_id": run_id, "module": "scrape-check", "started_at": _iso(_now()), "finished_at": _iso(_now()),
            "summary": {k: sum(1 for r in results if r["status"] == k) for k in ("pass", "warn", "fail", "error", "skip")},
            "services": results,
        })

        for page, message, context in SEED_CHATS:
            inv_id = str(uuid.uuid4())
            db.create_investigation(inv_id, message, "claude-haiku-5-5", agent="radar", page=page,
                                    thread_id=str(uuid.uuid4()), context=context)
            db.finish_investigation(inv_id, **chat_answer(message, context))
    finally:
        STEP_DELAY_S = delay
