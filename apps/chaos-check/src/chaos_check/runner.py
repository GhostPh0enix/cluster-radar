"""Průběh jednoho běhu (spec 60): předkontrola → porucha → čekání na alert → konec poruchy → obnova → úklid.

Čas a čekání jsou injektované (`clock`, `sleep`), aby šel běh testovat bez skutečného čekání.
Výstup je běh podle spec 01 (`module: chaos-check`) doplněný o časovou osu.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from .clients import NATIVE, ClientError, Cluster, Monitoring, duration_s

INJECT_TIMEOUT_S = 60
DELETE_TIMEOUT_S = 60
from .config import Config


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Run:
    def __init__(self, scenario: dict[str, Any], cfg: Config, cluster: Cluster, monitoring: Monitoring,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep):
        self.s = scenario
        self.cfg = cfg
        self.cluster = cluster
        self.mon = monitoring
        self.clock = clock
        self.sleep = sleep
        self.run_id = str(uuid.uuid4())
        self.t0 = clock()
        self.chaos_name = f"cr-{scenario['id'].lower()}-{self.run_id[:8]}"
        self.state: dict[str, Any] = {
            "run_id": self.run_id,
            "module": "chaos-check",
            "scenario": {k: scenario.get(k) for k in ("id", "title", "description", "kind", "duration",
                                                       "expected_alert", "expected_result")},
            "status": "running",
            "phase": "preflight",
            "started_at": iso(self.t0),
            "finished_at": None,
            "timeline": [],
            "findings": [],
            "summary": None,
            "result": None,
            "matches_expectation": None,
            "error": None,
        }

    # ------------------------------------------------------------------ pomocné

    def _event(self, event: str, detail: str = "") -> None:
        self.state["timeline"].append(
            {"at": iso(self.clock()), "offset_s": round(self.clock() - self.t0), "event": event, "detail": detail}
        )

    def _finding(self, check: str, status: str, message: str, evidence: list[dict[str, str]] | None = None) -> None:
        self.state["findings"].append({
            "module": "chaos-check",
            "check": check,
            "status": status,
            "confidence": "high",
            "target": {"kind": "Service", "namespace": self.cfg.namespace, "name": self.cfg.service},
            "message": message,
            "evidence": evidence or [],
        })

    def _wait_until(self, condition: Callable[[], bool], timeout_s: float) -> float | None:
        """Čeká na podmínku, vrátí počet sekund do splnění, nebo None po timeoutu."""
        start = self.clock()
        while True:
            if condition():
                return self.clock() - start
            if self.clock() - start >= timeout_s:
                return None
            self.sleep(self.cfg.poll_s)

    # ------------------------------------------------------------------ běh

    def execute(self) -> dict[str, Any]:
        s, alert = self.s, self.s["expected_alert"]
        injected = False     # objekt poruchy existuje a je potřeba ho uklidit
        took_effect = False  # porucha se opravdu projevila (Chaos Mesh AllInjected)
        try:
            # 1. Předkontrola
            rule = self.mon.rule_exists(alert)
            self._finding("alert_rule_present", "pass" if rule else "fail",
                          f"Pravidlo {alert} {'existuje' if rule else 'v Prometheu neexistuje'}.",
                          [{"source": "prometheus", "query": "/api/v1/rules", "result": f"{alert}: {'ano' if rule else 'ne'}"}])
            up, firing = self.mon.target_up(), self.mon.alert_firing(alert)
            healthy = up is True and not firing
            self._finding("preflight_healthy", "pass" if healthy else "fail",
                          "Služba je v pořádku, alert nefiruje." if healthy else
                          f"Služba není v pořádku před poruchou (up={up}, alert firing={firing}). Porucha se nespustí.",
                          [{"source": "prometheus", "query": f"up{{namespace={self.cfg.namespace},service={self.cfg.service}}}",
                            "result": str(up)}])
            self._event("preflight", f"pravidlo={'ano' if rule else 'ne'}, target up={up}")
            if not healthy:
                return self._finish()

            # 2. Porucha
            self.state["phase"] = "chaos"
            spec = dict(s.get("spec") or {})
            if s["kind"] in NATIVE:
                spec["podSelector"] = {"matchLabels": {"app": self.cfg.service}}
            else:
                spec["selector"] = {"namespaces": [self.cfg.namespace], "labelSelectors": {"app": self.cfg.service}}
                spec["duration"] = s["duration"]
            self.cluster.create_chaos(s["kind"], self.chaos_name, spec)
            injected = True
            t_inject = self.clock()
            self._event("chaos_started", f"{s['kind']} {self.chaos_name}, trvání {s['duration']}")

            # 2b. Projevila se porucha? Bez toho by chybějící alert vypadal jako slepé místo.
            last: dict[str, Any] = {}

            def active() -> bool:
                last.update(self.cluster.chaos_status(s["kind"], self.chaos_name))
                return bool(last.get("injected"))

            took = self._wait_until(active, INJECT_TIMEOUT_S)
            if took is None:
                msg = last.get("message") or "Chaos Mesh poruchu neaplikoval."
                self._finding("chaos_injected", "error", f"Poruchu se nepodařilo vyvolat: {msg}",
                              [{"source": "k8s", "query": f"{s['kind']}/{self.chaos_name} status", "result": msg[:500]}])
                self._event("chaos_failed", msg[:300])
                self.state["error"] = f"Poruchu se nepodařilo vyvolat, výsledek se nevyhodnocuje: {msg[:300]}"
                return self._finish(status="error")
            took_effect = True
            self._finding("chaos_injected", "pass", f"Porucha působí ({round(took)} s po vytvoření).")

            # 3. Alert
            self.state["phase"] = "waiting_alert"
            fired = self._wait_until(lambda: self.mon.alert_firing(alert), float(s.get("alert_timeout_s", 180)))
            if fired is not None:
                self._event("alert_fired", f"{alert} za {round(fired)} s")
                self._finding("alert_fired", "pass", f"Alert {alert} přišel {round(fired)} s po začátku poruchy.",
                              [{"source": "alertmanager", "query": f'alertname="{alert}"', "result": f"active po {round(fired)} s"}])
            else:
                self._event("alert_missing", f"{alert} nepřišel do {s.get('alert_timeout_s', 180)} s")
                self._finding("alert_fired", "fail",
                              f"Alert {alert} nepřišel do {s.get('alert_timeout_s', 180)} s. Slepé místo v alertingu.",
                              [{"source": "alertmanager", "query": f'alertname="{alert}"', "result": "žádný aktivní alert"}])

            # 4. Konec poruchy (doběhne trvání, pak se objekt smaže)
            self.state["phase"] = "chaos_ending"
            remaining = t_inject + duration_s(s["duration"]) - self.clock()
            while remaining > 0:
                self.sleep(min(self.cfg.poll_s, remaining))
                remaining = t_inject + duration_s(s["duration"]) - self.clock()
            self._remove(s["kind"], took_effect)
            injected = False
            self._event("chaos_ended", self.chaos_name)

            # 5. Obnova
            self.state["phase"] = "recovery"
            rec_timeout = float(s.get("recovery_timeout_s", 300))
            recovered = self._wait_until(lambda: self.mon.target_up() is True, rec_timeout)
            self._finding("service_recovered", "pass" if recovered is not None else "fail",
                          f"Služba se obnovila za {round(recovered)} s." if recovered is not None
                          else f"Služba se neobnovila do {round(rec_timeout)} s.")
            if recovered is not None:
                self._event("service_recovered", f"za {round(recovered)} s")
            if fired is not None:
                resolved = self._wait_until(lambda: not self.mon.alert_firing(alert), rec_timeout)
                self._finding("alert_resolved", "pass" if resolved is not None else "fail",
                              "Alert zmizel." if resolved is not None else f"Alert nezmizel do {round(rec_timeout)} s.")
                if resolved is not None:
                    self._event("alert_resolved", f"za {round(resolved)} s")
            else:
                self._finding("alert_resolved", "skip", "Alert nepřišel, není co ukončit.")
            return self._finish()
        except ClientError as exc:
            self.state["error"] = str(exc)
            self._event("error", str(exc))
            return self._finish(status="error")
        except Exception as exc:  # noqa: BLE001 - běh musí vždy uklidit a skončit
            self.state["error"] = f"Neočekávaná chyba: {type(exc).__name__}"
            self._event("error", self.state["error"])
            return self._finish(status="error")
        finally:
            if injected:
                try:
                    self._remove(s["kind"], took_effect)
                    self._event("cleanup", f"{self.chaos_name} smazán")
                except Exception:  # noqa: BLE001
                    self._event("cleanup_failed", f"{self.chaos_name} se nepodařilo smazat, Chaos Mesh ho ukončí po {s['duration']}")

    def _remove(self, kind: str, took_effect: bool) -> None:
        """Smaže objekt poruchy a počká, až zmizí. Neprojevenou poruchu drží finalizer Chaos Mesh: ten se odebere.
        Projevenou poruchu nikdy (finalizer hlídá, že se síť nebo proces opravdu obnoví)."""
        self.cluster.delete_chaos(kind, self.chaos_name)
        gone = self._wait_until(lambda: not self.cluster.chaos_status(kind, self.chaos_name)["exists"], DELETE_TIMEOUT_S)
        if gone is None and not took_effect:
            self.cluster.force_remove_finalizers(kind, self.chaos_name)
            self._event("cleanup_forced", f"{self.chaos_name}: odebrán finalizer neprojevené poruchy")
        elif gone is None:
            self._event("cleanup_pending", f"{self.chaos_name} čeká na obnovu v Chaos Mesh")

    def _finish(self, status: str = "done") -> dict[str, Any]:
        findings = self.state["findings"]
        self.state["summary"] = {k: sum(1 for f in findings if f["status"] == k) for k in ("pass", "warn", "fail", "error", "skip")}
        if status == "done":
            self.state["result"] = "fail" if any(f["status"] == "fail" for f in findings) else "pass"
            self.state["matches_expectation"] = self.state["result"] == self.s.get("expected_result", "pass")
        self.state["status"] = status
        self.state["phase"] = "finished"
        self.state["finished_at"] = iso(self.clock())
        return self.state
