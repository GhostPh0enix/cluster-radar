"""One run for one Service: SC1–SC8 in order, run JSON (spec 01)."""

import logging
import re
import time
import uuid
from datetime import datetime, timezone

from . import checks
from .config import Config

log = logging.getLogger("scrape_check")

STATUSES = ["pass", "warn", "fail", "error", "skip"]
# Kubernetes object names (DNS-1123 label). Also keeps PromQL label values safe.
_NAME = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")


def validate_name(kind: str, value: str) -> str:
    if not isinstance(value, str) or not _NAME.match(value):
        raise ValueError(f"neplatný {kind}: {value!r} (očekávám jméno objektu Kubernetes, např. podinfo)")
    return value


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_checks(cfg: Config, kube, prom, namespace: str, service: str) -> list[dict]:
    ctx = checks.Ctx(namespace=namespace, service_name=service, prometheus_cr=cfg.prometheus_cr_ref,
                     series_window=cfg.series_window)
    findings = []
    for name, fn, needs in checks.ORDER:
        if needs and ctx.service is None:
            findings.append(checks.skipped(ctx, name, needs))
            continue
        try:
            findings.append(fn(ctx, kube, prom))
        except Exception as e:  # API down, RBAC, a bug: the run must still return all 8 findings
            log.warning("check failed", extra={"fields": {"check": name, "service": ctx.ref,
                                                          "error": f"{type(e).__name__}: {e}"}})
            findings.append(checks.errored(ctx, name, e))
    return findings


def run(cfg: Config, kube, prom, namespace: str, service: str) -> dict:
    validate_name("namespace", namespace)
    validate_name("service", service)
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    findings = run_checks(cfg, kube, prom, namespace, service)
    summary = {s: 0 for s in STATUSES}
    for f in findings:
        summary[f["status"]] += 1
    result = {
        "run_id": str(uuid.uuid4()),
        "module": checks.MODULE,
        "started_at": _iso(started),
        "finished_at": _iso(datetime.now(timezone.utc)),
        "summary": summary,
        "findings": findings,
    }
    ff = first_fail(result)
    log.info("run finished", extra={"fields": {
        "run_id": result["run_id"], "service": f"{namespace}/{service}", "summary": summary,
        "first_fail": ff, "duration_s": round(time.monotonic() - t0, 3)}})
    return result


def first_fail(run_result: dict) -> str | None:
    """Spec 30 tests: the first check with status `fail` (None = nothing failed)."""
    return next((f["check"] for f in run_result["findings"] if f["status"] == "fail"), None)
