"""One run: discover targets, run CC1–CC5 per target in parallel, build the run JSON (spec 01)."""

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import alerts, checks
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

    @property
    def overall(self) -> str:
        # skip není problém: CC1–CC5 ho mají jen za selhanou kontrolou (ta určí výsledek), CC6 bez Prometheu.
        checked = [f["status"] for f in self.findings if f["status"] != "skip"] or ["skip"]
        return max(checked, key=SEVERITY.__getitem__)

    @property
    def message(self) -> str:
        """Spec 20: „3/5 prošlo. Pozor: tls_match, http_reachable.“"""
        # CC6 bez Prometheu (skip) se nepočítá: kontrola neproběhla, cíl kvůli ní nemá být „5/6“.
        counted = [f for f in self.findings if not (f["check"] == "alert_present" and f["status"] == "skip")]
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

    def first(x):
        return x[0] if isinstance(x, tuple) else x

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
    if cd is None:
        res["tls_match"] = checks.skipped(t, "tls_match", "secret_present")
    elif not dns_ok:
        res["tls_match"] = checks.skipped(t, "tls_match", "dns_resolve")
    else:
        res["tls_match"] = first(safe("tls_match", checks.cc4_tls_match, t, ips[0], cd, cfg))
    # CC5
    if not dns_ok:
        res["http_reachable"] = checks.skipped(t, "http_reachable", "dns_resolve")
    else:
        res["http_reachable"] = first(safe("http_reachable", checks.cc5_http_reachable, t, ips[0], cfg))
    # CC6 (nezávisí na ostatních)
    res["alert_present"] = safe("alert_present", checks.cc6_alert_present, t,
                                alert_info or alerts.AlertInfo(configured=False))

    tr = TargetResult(t, [res[c] for c in CHECKS], cd.not_after if cd else None)
    log.info(tr.message, extra={"fields": {"host": t.host, "secret": t.secret_ref, "overall": tr.overall}})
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


def run(cfg: Config, kube, namespace: str | None = None, now: datetime | None = None) -> RunResult:
    """Raises if target discovery fails (e.g. no RBAC): a partial target list would hide problems."""
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    targets = discover(kube, namespace)
    targets.sort(key=lambda t: (t.host, t.secret_namespace, t.secret_name))
    info = alerts.collect(cfg.prometheus_url, cfg.timeout_s)
    with ThreadPoolExecutor(max_workers=cfg.concurrency, thread_name_prefix="check") as pool:
        results = list(pool.map(lambda t: check_target(t, kube, cfg, now, info), targets))
    rr = RunResult(build_run(str(uuid.uuid4()), started, datetime.now(timezone.utc), results), results, namespace)
    log.info("run finished", extra={"fields": {
        "run_id": rr.run["run_id"], "namespace": namespace, "targets": len(targets),
        "summary": rr.run["summary"], "duration_s": round(time.monotonic() - t0, 3)}})
    return rr
