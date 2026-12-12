"""One run: discover targets, run CC1–CC6 per target in parallel, build the run JSON (spec 01).
Plus the agent/web tools of spec 21: list targets, check one host (in the cluster or outside)."""

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from cryptography import x509

from . import alerts, certs, checks
from .checks import CHECKS
from .config import Config
from .discovery import Target, discover

log = logging.getLogger("cert_check")

STATUSES = ["pass", "warn", "fail", "error", "skip"]
# Worst first when computing the overall result of a target. skip is not a problem in itself.
SEVERITY = {"pass": 0, "skip": 1, "warn": 2, "error": 3, "fail": 4}


@dataclass
class TargetResult:
    target: Target
    findings: list[dict]
    not_after: datetime | None = None  # from the Secret (CC1 pass)
    # Only for result.certificate (spec 21, public fields). Never serialized as PEM.
    secret_cert: x509.Certificate | None = None
    server_cert: x509.Certificate | None = None

    @property
    def overall(self) -> str:
        # skip není problém: CC1–CC5 ho mají jen za selhanou kontrolou (ta určí výsledek), CC6 bez Prometheu.
        checked = [f["status"] for f in self.findings if f["status"] != "skip"] or ["skip"]
        return max(checked, key=SEVERITY.__getitem__)

    @property
    def message(self) -> str:
        """Spec 20: „3/5 prošlo. Pozor: tls_match, http_reachable.“"""
        # CC6 bez Prometheu (skip) se nepočítá: kontrola neproběhla, cíl kvůli ní nemá být „5/6“.
        # Host mimo cluster (spec 21): secret_present se neprovádí, také se nepočítá.
        counted = [f for f in self.findings if not (f["status"] == "skip" and (
            f["check"] == "alert_present" or (f["check"] == "secret_present" and self.target.kind == "External")))]
        ok = sum(f["status"] == "pass" for f in counted)
        bad = [f["check"] for f in counted if f["status"] in ("warn", "fail", "error")]
        msg = f"{ok}/{len(counted)} prošlo."
        return msg + (f" Pozor: {', '.join(bad)}." if bad else "")


@dataclass
class RunResult:
    run: dict
    targets: list[TargetResult] = field(default_factory=list)
    namespace: str | None = None


def check_target(t: Target, kube, cfg: Config, now: datetime | None = None,
                 alert_info: alerts.AlertInfo | None = None) -> TargetResult:
    res: dict[str, dict] = {}

    def safe(check, fn, *args):
        try:
            return fn(*args)
        except Exception as e:  # a bug or an unexpected library error must not kill the run
            log.exception("check crashed", extra={"fields": {"host": t.host, "check": check}})
            return checks.errored(t, check, e)

    def split(x, default=None):
        return x if isinstance(x, tuple) else (x, default)

    # CC1
    r1 = safe("secret_present", checks.cc1_secret_present, t, kube)
    res["secret_present"], cd = (r1 if isinstance(r1, tuple) else (r1, None))
    # CC2
    if cd is None:
        res["secret_validity"] = checks.skipped(t, "secret_validity", "secret_present")
    else:
        res["secret_validity"] = safe("secret_validity", checks.cc2_secret_validity, t, cd, now)
    # CC3
    r3 = safe("dns_resolve", checks.cc3_dns_resolve, t, cfg)
    res["dns_resolve"], ips = (r3 if isinstance(r3, tuple) else (r3, []))
    dns_ok = res["dns_resolve"]["status"] == "pass" and ips
    # CC4
    srv = None
    if cd is None:
        res["tls_match"] = checks.skipped(t, "tls_match", "secret_present")
    elif not dns_ok:
        res["tls_match"] = checks.skipped(t, "tls_match", "dns_resolve")
    else:
        res["tls_match"], srv = split(safe("tls_match", checks.cc4_tls_match, t, ips[0], cd, cfg))
    # CC5
    if not dns_ok:
        res["http_reachable"] = checks.skipped(t, "http_reachable", "dns_resolve")
    else:
        res["http_reachable"] = split(safe("http_reachable", checks.cc5_http_reachable, t, ips[0], cfg))[0]
    # CC6 (nezávisí na ostatních)
    res["alert_present"] = safe("alert_present", checks.cc6_alert_present, t,
                                alert_info or alerts.AlertInfo(configured=False))

    tr = TargetResult(t, [res[c] for c in CHECKS], cd.not_after if cd else None,
                      secret_cert=cd.leaf if cd else None, server_cert=srv)
    log.info(tr.message, extra={"fields": {"host": t.host, "secret": t.secret_ref, "overall": tr.overall}})
    return tr


def external_target(host: str) -> Target:
    """A host with no Ingress/Gateway in the cluster (spec 21). No Secret."""
    return Target("External", "", host, host, "", "")


def check_external(t: Target, cfg: Config, now: datetime | None = None) -> TargetResult:
    """Spec 21, host outside the cluster: only network checks, same order and dependencies as CC1–CC6.
    secret_present and alert_present = skip; tls_match = valid certificate for the host; secret_validity
    from the server certificate."""
    res: dict[str, dict] = {}

    def safe(check, fn, *args):
        try:
            return fn(*args)
        except Exception as e:
            log.exception("check crashed", extra={"fields": {"host": t.host, "check": check}})
            return checks.errored(t, check, e)

    res["secret_present"] = checks.not_in_cluster(t, "secret_present")
    r3 = safe("dns_resolve", checks.cc3_dns_resolve, t, cfg)
    res["dns_resolve"], ips = (r3 if isinstance(r3, tuple) else (r3, []))
    dns_ok = res["dns_resolve"]["status"] == "pass" and ips
    srv = None
    if not dns_ok:
        res["tls_match"] = checks.skipped(t, "tls_match", "dns_resolve")
        res["http_reachable"] = checks.skipped(t, "http_reachable", "dns_resolve")
    else:
        r4 = safe("tls_match", checks.cc4_server_valid, t, ips[0], cfg, now)
        res["tls_match"], srv = (r4 if isinstance(r4, tuple) else (r4, None))
        res["http_reachable"] = safe("http_reachable", checks.cc5_http_reachable, t, ips[0], cfg)
    if srv is None:
        res["secret_validity"] = checks.skipped(t, "secret_validity", "dns_resolve" if not dns_ok else "tls_match")
    else:
        cd = checks.CertData(leaf=srv, fingerprint=certs.fingerprint(srv), not_after=certs.not_after(srv))
        res["secret_validity"] = safe("secret_validity", checks.cc2_secret_validity, t, cd, now,
                                      "tls", f"server certificate {t.host} notAfter, SAN")
    res["alert_present"] = checks.not_in_cluster(t, "alert_present")
    tr = TargetResult(t, [res[c] for c in CHECKS], server_cert=srv)
    log.info(tr.message, extra={"fields": {"host": t.host, "overall": tr.overall, "in_cluster": False}})
    return tr


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_run(run_id: str, started: datetime, finished: datetime, results: list[TargetResult]) -> dict:
    """The only place that defines the output shape: 6 findings per target (CC1–CC6), fixed check order."""
    findings = [f for r in results for f in r.findings]
    summary = {s: 0 for s in STATUSES}
    for f in findings:
        summary[f["status"]] += 1
    return {
        "run_id": run_id,
        "module": "cert-check",
        "started_at": _iso(started),
        "finished_at": _iso(finished),
        "summary": summary,
        "findings": findings,
        # Spec 01 targets[]: souhrn za cíl (nejhorší status, zpráva podle spec 20) a stav každé kontroly.
        "targets": [
            {"target": r.target.as_contract(), "status": r.overall, "message": r.message,
             "checks": {f["check"]: f["status"] for f in r.findings}}
            for r in results
        ],
    }


def _sorted(targets: list[Target]) -> list[Target]:
    return sorted(targets, key=lambda t: (t.host, t.secret_namespace, t.secret_name))


def run(cfg: Config, kube, namespace: str | None = None, now: datetime | None = None,
        hosts: list[str] | None = None) -> RunResult:
    """Raises if target discovery fails (e.g. no RBAC): a partial target list would hide problems.
    `hosts` (spec 21): only targets with these hosts (None = all)."""
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    targets = discover(kube, namespace)
    if hosts is not None:
        wanted = set(hosts)
        targets = [t for t in targets if t.host in wanted]
    targets = _sorted(targets)
    info = alerts.collect(cfg.prometheus_url, cfg.timeout_s)
    with ThreadPoolExecutor(max_workers=cfg.concurrency, thread_name_prefix="check") as pool:
        results = list(pool.map(lambda t: check_target(t, kube, cfg, now, info), targets))
    rr = RunResult(build_run(str(uuid.uuid4()), started, datetime.now(timezone.utc), results), results, namespace)
    log.info("run finished", extra={"fields": {
        "run_id": rr.run["run_id"], "namespace": namespace, "hosts": hosts, "targets": len(targets),
        "summary": rr.run["summary"], "duration_s": round(time.monotonic() - t0, 3)}})
    return rr


def list_targets(kube) -> list[dict]:
    """Spec 21 `GET /api/v1/targets`: hosts from Ingress and Gateway (discovery), one entry per object + host.
    Secret names are not part of the output."""
    seen, out = set(), []
    for t in _sorted(discover(kube, None)):
        key = (t.kind, t.namespace, t.name, t.host)
        if key not in seen:
            seen.add(key)
            out.append(t.as_contract())
    return out


def _cluster_targets(kube, host: str) -> list[Target]:
    """Targets for `host`: exact host first; otherwise wildcard targets (`*.a.cz`) that cover it,
    checked as the concrete host (a wildcard itself cannot be resolved or connected to)."""
    targets = discover(kube, None)
    exact = [t for t in targets if t.host == host]
    if exact:
        return _sorted(exact)
    return _sorted([replace(t, host=host) for t in targets
                    if t.host.startswith("*.") and certs.host_matches(host, t.host)])


def certificate(results: list[TargetResult], now: datetime | None = None) -> dict | None:
    """Spec 21 `result.certificate`: what the server returned; if the server was not reached, the leaf from
    the Secret (`source: secret`); otherwise None. Public fields only."""
    for r in results:
        if r.server_cert is not None:
            return certs.public_info(r.server_cert, "server", now)
    for r in results:
        if r.secret_cert is not None:
            return certs.public_info(r.secret_cert, "secret", now)
    return None


def check_host(cfg: Config, kube, host: str, port: int = 443, now: datetime | None = None) -> dict:
    """Spec 21 `POST /api/v1/check-host`. `host` and `port` must already be validated (validate.py).
    Host in the cluster: CC1–CC6 for every target with this host. Otherwise: network checks only.
    Raises if target discovery fails (we could not tell whether the host is in the cluster)."""
    started = datetime.now(timezone.utc)
    cfg = replace(cfg, tls_port=port)
    targets = _cluster_targets(kube, host)
    if targets:
        info = alerts.collect(cfg.prometheus_url, cfg.timeout_s)
        with ThreadPoolExecutor(max_workers=cfg.concurrency, thread_name_prefix="check") as pool:
            results = list(pool.map(lambda t: check_target(t, kube, cfg, now, info), targets))
    else:
        results = [check_external(external_target(host), cfg, now)]
    out = build_run(str(uuid.uuid4()), started, datetime.now(timezone.utc), results)
    out["certificate"] = certificate(results, now)
    log.info("check-host finished", extra={"fields": {
        "run_id": out["run_id"], "host": host, "port": port, "in_cluster": bool(targets), "summary": out["summary"]}})
    return out
