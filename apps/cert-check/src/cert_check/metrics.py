"""Prometheus text exposition of the last full run (spec 20, „Metriky a alert“).

Rendered from a snapshot, not from long-lived Gauges: a host that disappears from the cluster
disappears from /metrics, so it cannot keep an alert firing forever.
"""

from .checks import CHECKS
from .runner import SEVERITY, RunResult

STATUS_VALUE = {"pass": 0, "warn": 1, "fail": 2, "error": 3, "skip": 4}
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(**kv) -> str:
    return "{" + ",".join(f'{k}="{_esc(str(v))}"' for k, v in kv.items()) + "}"


def render(last: RunResult | None, last_run_ts: float | None = None, duration_s: float | None = None) -> str:
    out = [
        "# HELP clusterradar_cert_not_after_timestamp_seconds notAfter of the certificate in the Secret (last run).",
        "# TYPE clusterradar_cert_not_after_timestamp_seconds gauge",
    ]
    not_after = {}
    status: dict[tuple[str, str], str] = {}
    if last:
        for tr in last.targets:
            t = tr.target
            if tr.not_after is not None:
                not_after[(t.secret_namespace, t.secret_name, t.host)] = tr.not_after.timestamp()
            for f in tr.findings:
                # One host can be served by several Secrets; a series must be unique -> keep the worst.
                key = (t.host, f["check"])
                if key not in status or SEVERITY[f["status"]] > SEVERITY[status[key]]:
                    status[key] = f["status"]
    for (ns, secret, host), ts in sorted(not_after.items()):
        labels = _labels(namespace=ns, secret=secret, host=host)
        out.append(f"clusterradar_cert_not_after_timestamp_seconds{labels} {ts:.0f}")
    out += [
        "# HELP clusterradar_cert_check_status Result of a check (0 pass, 1 warn, 2 fail, 3 error, 4 skip).",
        "# TYPE clusterradar_cert_check_status gauge",
    ]
    order = {c: i for i, c in enumerate(CHECKS)}
    for (host, check), st in sorted(status.items(), key=lambda kv: (kv[0][0], order[kv[0][1]])):
        out.append(f"clusterradar_cert_check_status{_labels(host=host, check=check)} {STATUS_VALUE[st]}")
    out += [
        "# HELP clusterradar_cert_check_last_run_timestamp_seconds End of the last full run (0 = no run yet).",
        "# TYPE clusterradar_cert_check_last_run_timestamp_seconds gauge",
        f"clusterradar_cert_check_last_run_timestamp_seconds {last_run_ts or 0:.0f}",
    ]
    if duration_s is not None:
        out += [
            "# HELP clusterradar_cert_check_last_run_duration_seconds Duration of the last full run.",
            "# TYPE clusterradar_cert_check_last_run_duration_seconds gauge",
            f"clusterradar_cert_check_last_run_duration_seconds {duration_s:.3f}",
        ]
    return "\n".join(out) + "\n"
