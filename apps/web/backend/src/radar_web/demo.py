"""Ukázková data pro RADAR_DEMO=1: UI jde vyvíjet a předvádět bez clusteru."""

from __future__ import annotations

import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .clients import add_targets

HOSTS = [
    ("radar.gphoenix.eu", "radar", "envoy-gateway-system"),
    ("argo.gphoenix.eu", "radar", "envoy-gateway-system"),
    ("grafana.gphoenix.eu", "radar", "envoy-gateway-system"),
    ("shop.demo.test", "shop", "demo"),
]
CHECKS = ["secret_present", "secret_validity", "dns_resolve", "tls_match", "http_reachable", "alert_present"]


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def cert_check_run(broken: bool = True) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    findings = []
    for host, name, ns in HOSTS:
        target = {"kind": "Gateway", "namespace": ns, "name": name, "host": host}
        for check in CHECKS:
            status, message = "pass", "Kontrola prošla."
            if check == "alert_present":
                message = "Alert na vypršení existuje (ClusterRadarCertExpiring) a host má data."
            if check == "secret_validity":
                days = 61 if host != "shop.demo.test" else 12
                status = "pass" if days > 21 else "warn"
                message = f"Certifikát vyprší za {days} dní."
            if broken and host == "shop.demo.test" and check == "tls_match":
                status, message = "fail", "Služba vrací jiný certifikát, než je v Secretu."
            if broken and host == "shop.demo.test" and check == "http_reachable":
                status, message = "skip", "Nespuštěno, předchozí kontrola selhala."
            findings.append(
                {
                    "module": "cert-check",
                    "check": check,
                    "status": status,
                    "confidence": "high",
                    "target": target,
                    "message": message,
                    "evidence": [{"source": "tls", "query": f"handshake {host}:443", "result": "ukázková data"}],
                }
            )
    summary = {s: sum(1 for f in findings if f["status"] == s) for s in ("pass", "warn", "fail", "error", "skip")}
    return add_targets(
        {
            "run_id": str(uuid.uuid4()),
            "module": "cert-check",
            "started_at": _iso(started),
            "finished_at": _iso(started + timedelta(seconds=3)),
            "summary": summary,
            "findings": findings,
        }
    )


DIAGNOSES = [
    {
        "service": {"namespace": "scn-07", "name": "podinfo"},
        "root_cause": "network_policy_drop",
        "confidence": "high",
        "summary": "NetworkPolicy deny-monitoring zahazuje provoz z Promethea na port 9898.",
        "steps": [
            {"n": 1, "tool": "k8s_get_resources", "observation": "ServiceMonitor podinfo existuje, label release: kps"},
            {"n": 2, "tool": "prometheus_query_tool", "observation": "up{namespace=\"scn-07\"} = 0"},
            {"n": 3, "tool": "hubble_drops", "observation": "12× DROPPED, POLICY_DENIED z monitoring"},
            {"n": 4, "tool": "k8s_get_resources", "observation": "NetworkPolicy deny-monitoring povoluje jen ns app"},
        ],
        "evidence": [{"source": "hubble", "query": "monitoring → scn-07:9898", "result": "DROPPED ×12"}],
        "recommendation": "Povolit ingress z namespace monitoring na port 9898.",
    },
    {
        "service": {"namespace": "scn-10", "name": "podinfo"},
        "root_cause": "no_endpoints",
        "confidence": "high",
        "summary": "Service podinfo má selector app: podinfo-v2, žádný pod ho nemá, Service nemá endpointy.",
        "steps": [
            {"n": 1, "tool": "k8s_get_resources", "observation": "EndpointSlice podinfo je prázdný"},
            {"n": 2, "tool": "k8s_get_resources", "observation": "Pody mají label app: podinfo"},
        ],
        "evidence": [{"source": "k8s", "query": "endpointslices -n scn-10", "result": "endpoints: []"}],
        "recommendation": "Opravit selector Service na app: podinfo.",
    },
]


def agent_answer(question: str) -> dict[str, Any]:
    time.sleep(2.5)
    diagnosis = DIAGNOSES[0] if "07" in question or "síť" in question.lower() else random.choice(DIAGNOSES)
    return {
        "answer": "Ukázková odpověď (RADAR_DEMO=1). " + diagnosis["summary"],
        "diagnosis": diagnosis,
        "tool_calls": len(diagnosis["steps"]),
        "duration_s": 2.5,
    }


def seed(db) -> None:
    """Naplní prázdnou DB pár běhy, aby přehled nebyl prázdný."""
    for broken in (False, True):
        run = cert_check_run(broken=broken)
        db.create_run(run["run_id"], "cert-check", trigger="schedule" if not broken else "manual")
        db.finish_run(run["run_id"], run)
    for question, diag in (
        ("Ze služby podinfo v namespace scn-10 nechodí metriky. Proč?", DIAGNOSES[1]),
        ("Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?", DIAGNOSES[0]),
    ):
        inv_id = str(uuid.uuid4())
        db.create_investigation(inv_id, question, "claude-haiku-5-5")
        db.finish_investigation(
            inv_id, answer="Ukázková odpověď.", diagnosis=diag, tool_calls=len(diag["steps"]), duration_s=18.4
        )


def measure_answer(expected: str) -> dict[str, Any]:
    """Demo odpověď pro měření: většinou správná příčina, občas chyba (aby bylo co ukázat)."""
    time.sleep(0.4)
    correct = random.random() < 0.85
    rc = expected if correct else random.choice([d["root_cause"] for d in DIAGNOSES if d["root_cause"] != expected])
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
