"""Průběh jednoho běhu (spec 60, 61): předkontrola → porucha → čekání na alert → konec poruchy → obnova → úklid.

Porucha podle `kind`:
- PodChaos / StressChaos: jeden objekt Chaos Mesh na každou cílovou službu (selektor = Service.spec.selector),
- NetworkPolicy: jedna NetworkPolicy na službu (podSelector = Service.spec.selector),
- NodeFailure: cordon workeru (anotace cluster-radar/cordoned-by=<run_id>) + PodChaos pod-failure se selektorem
  `nodes: [node]` a `namespaces` = povolené namespace. Na konci smazat a uncordon, i při chybě (`finally`).

Čas a čekání jsou injektované (`clock`, `sleep`), aby šel běh testovat bez skutečného čekání.
Výstup je běh podle spec 01 (`module: chaos-check`) doplněný o časovou osu a plán.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from .clients import CORDON_ANNOTATION, NATIVE, ClientError, Cluster, Monitoring, duration_s
from .config import Config
from .scenario import ScenarioError, node_problems, normalize, resolve

INJECT_TIMEOUT_S = 60
DELETE_TIMEOUT_S = 60


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Run:
    def __init__(self, scenario: dict[str, Any], cfg: Config, cluster: Cluster, monitoring: Monitoring,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
                 plan: dict[str, Any] | None = None):
        self.s, _ = normalize(scenario, cfg, require_id=False)   # starý tvar (K1–K4) → v2
        self.s["id"] = self.s["id"] or "inline"
        self.cfg = cfg
        self.cluster = cluster
        self.mon = monitoring
        self.clock = clock
        self.sleep = sleep
        self.plan = plan
        self.run_id = str(uuid.uuid4())
        self.t0 = clock()
        self.chaos_name = f"cr-{self.s['id'].lower()}-{self.run_id[:8]}"
        self.ns: str = self.s["target"]["namespace"]
        self.services: list[str] = self.s["target"]["services"]
        self.labels = self.s["expected_alert_labels"] or None
        self.objects: list[dict[str, Any]] = []   # vytvořené objekty poruchy: kind, name, namespace, injected
        self.node: str | None = None              # node, na kterém proběhl (nebo se zkusil) cordon
        self.state: dict[str, Any] = {
            "run_id": self.run_id,
            "module": "chaos-check",
            "scenario": {k: self.s.get(k) for k in ("id", "title", "description", "kind", "duration", "target",
                                                     "expected_alert", "expected_alert_labels", "expected_result",
                                                     "source")},
            "plan": plan,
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
            "target": {"kind": "Service", "namespace": self.ns, "name": ", ".join(self.services)},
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

    def _all_up(self) -> bool:
        return all(v is True for v in self.mon.target_up(self.ns, self.services).values())

    def _up_query(self) -> str:
        return f'up{{namespace="{self.ns}",service=~"{"|".join(self.services)}"}}'

    # ------------------------------------------------------------------ běh

    def execute(self) -> dict[str, Any]:
        s, alert = self.s, self.s["expected_alert"]
        try:
            if self.plan is None:  # Run bez předchozí validace (testy): pravidla a plán teď
                _, self.plan = resolve(s, self.cfg, self.cluster, None)
                self.state["plan"] = self.plan

            # 1. Předkontrola
            rule = self.mon.rule_exists(alert)
            self._finding("alert_rule_present", "pass" if rule else "fail",
                          f"Pravidlo {alert} {'existuje' if rule else 'v Prometheu neexistuje'}.",
                          [{"source": "prometheus", "query": "/api/v1/rules", "result": f"{alert}: {'ano' if rule else 'ne'}"}])
            ups, firing = self.mon.target_up(self.ns, self.services), self.mon.alert_firing(alert, self.labels)
            healthy = all(v is True for v in ups.values()) and not firing
            up_text = ", ".join(f"{k}={v}" for k, v in ups.items())
            self._finding("preflight_healthy", "pass" if healthy else "fail",
                          "Služby jsou v pořádku, alert nefiruje." if healthy else
                          f"Služby nejsou v pořádku před poruchou (up: {up_text}; alert firing={firing}). Porucha se nespustí.",
                          [{"source": "prometheus", "query": self._up_query(), "result": up_text}])
            self._event("preflight", f"pravidlo={'ano' if rule else 'ne'}, target up: {up_text}")
            if not healthy:
                return self._finish()

            # 2. Porucha
            self.state["phase"] = "chaos"
            self._inject()
            t_inject = self.clock()
            names = ", ".join(o["name"] for o in self.objects)
            self._event("chaos_started", f"{s['kind']} {names} v {self.ns}, trvání {s['duration']}")

            # 2b. Projevila se porucha? Bez toho by chybějící alert vypadal jako slepé místo.
            last: dict[str, str] = {}

            def active() -> bool:
                for o in self.objects:
                    if not o["injected"]:
                        st = self.cluster.chaos_status(o["kind"], o["name"], o["namespace"])
                        o["injected"] = bool(st.get("injected"))
                        if st.get("message"):
                            last["message"] = st["message"]
                return all(o["injected"] for o in self.objects)

            took = self._wait_until(active, INJECT_TIMEOUT_S)
            if took is None:
                msg = last.get("message") or "Chaos Mesh poruchu neaplikoval."
                pending = ", ".join(o["name"] for o in self.objects if not o["injected"])
                self._finding("chaos_injected", "error", f"Poruchu se nepodařilo vyvolat ({pending}): {msg}",
                              [{"source": "k8s", "query": f"{s['kind']}/{pending} status", "result": msg[:500]}])
                self._event("chaos_failed", msg[:300])
                self.state["error"] = f"Poruchu se nepodařilo vyvolat, výsledek se nevyhodnocuje: {msg[:300]}"
                return self._finish(status="error")
            self._finding("chaos_injected", "pass", f"Porucha působí ({round(took)} s po vytvoření).")

            # 3. Alert
            self.state["phase"] = "waiting_alert"
            timeout = s["alert_timeout_s"]
            query = f'alertname="{alert}"' + "".join(f',{k}="{v}"' for k, v in (self.labels or {}).items())
            fired = self._wait_until(lambda: self.mon.alert_firing(alert, self.labels), float(timeout))
            if fired is not None:
                self._event("alert_fired", f"{alert} za {round(fired)} s")
                self._finding("alert_fired", "pass", f"Alert {alert} přišel {round(fired)} s po začátku poruchy.",
                              [{"source": "alertmanager", "query": query, "result": f"active po {round(fired)} s"}])
            else:
                self._event("alert_missing", f"{alert} nepřišel do {timeout} s")
                self._finding("alert_fired", "fail",
                              f"Alert {alert} nepřišel do {timeout} s. Slepé místo v alertingu.",
                              [{"source": "alertmanager", "query": query, "result": "žádný aktivní alert"}])

            # 4. Konec poruchy (doběhne trvání, pak se objekty smažou a node se vrátí)
            self.state["phase"] = "chaos_ending"
            remaining = t_inject + duration_s(s["duration"]) - self.clock()
            while remaining > 0:
                self.sleep(min(self.cfg.poll_s, remaining))
                remaining = t_inject + duration_s(s["duration"]) - self.clock()
            self._remove_all()
            self._event("chaos_ended", names)
            if self.node:
                self._uncordon()

            # 5. Obnova
            self.state["phase"] = "recovery"
            rec_timeout = float(s["recovery_timeout_s"])
            recovered = self._wait_until(self._all_up, rec_timeout)
            self._finding("service_recovered", "pass" if recovered is not None else "fail",
                          f"Služby se obnovily za {round(recovered)} s." if recovered is not None
                          else f"Služby se neobnovily do {round(rec_timeout)} s.",
                          [{"source": "prometheus", "query": self._up_query(),
                            "result": "up" if recovered is not None else "down"}])
            if recovered is not None:
                self._event("service_recovered", f"za {round(recovered)} s")
            if fired is not None:
                resolved = self._wait_until(lambda: not self.mon.alert_firing(alert, self.labels), rec_timeout)
                self._finding("alert_resolved", "pass" if resolved is not None else "fail",
                              "Alert zmizel." if resolved is not None else f"Alert nezmizel do {round(rec_timeout)} s.")
                if resolved is not None:
                    self._event("alert_resolved", f"za {round(resolved)} s")
            else:
                self._finding("alert_resolved", "skip", "Alert nepřišel, není co ukončit.")
            return self._finish()
        except ScenarioError as exc:
            self.state["error"] = f"Scénář neprošel validací: {exc}"
            self._event("error", self.state["error"])
            return self._finish(status="error")
        except ClientError as exc:
            self.state["error"] = str(exc)
            self._event("error", str(exc))
            return self._finish(status="error")
        except Exception as exc:  # noqa: BLE001 - běh musí vždy uklidit a skončit
            self.state["error"] = f"Neočekávaná chyba: {type(exc).__name__}"
            self._event("error", self.state["error"])
            return self._finish(status="error")
        finally:
            self._cleanup()

    # ------------------------------------------------------------------ porucha a úklid

    def _inject(self) -> None:
        s, plan = self.s, self.plan or {}
        kind = s["kind"]
        if kind == "NodeFailure":
            node = plan["node"]
            problems = node_problems(self.cluster.list_nodes(), node)   # stav se mohl od validace změnit
            if problems:
                raise ClientError("Node nejde vyřadit: " + " ".join(problems))
            self.node = node
            self.cluster.cordon_node(node, self.run_id)
            self._event("node_cordoned", f"{node} (anotace {CORDON_ANNOTATION}={self.run_id})")
            spec = {"action": "pod-failure", "mode": "all", "duration": s["duration"],
                    "selector": {"nodes": [node], "namespaces": list(plan["namespaces"])}}
            self._create("PodChaos", self.chaos_name, spec)
            return
        services = plan["services"]
        for i, svc in enumerate(services):
            name = self.chaos_name if len(services) == 1 else f"{self.chaos_name}-{i + 1}"
            spec = {k: v for k, v in (s.get("spec") or {}).items() if k not in ("selector", "duration", "podSelector")}
            if kind in NATIVE:
                spec["podSelector"] = {"matchLabels": dict(svc["selector"])}
            else:
                spec.setdefault("mode", "all")
                spec["selector"] = {"namespaces": [self.ns], "labelSelectors": dict(svc["selector"])}
                spec["duration"] = s["duration"]
            self._create(kind, name, spec)

    def _create(self, kind: str, name: str, spec: dict[str, Any]) -> None:
        self.cluster.create_chaos(kind, name, spec, self.ns)
        self.objects.append({"kind": kind, "name": name, "namespace": self.ns, "injected": False})

    def _remove_all(self) -> None:
        while self.objects:
            self._remove(self.objects[0])
            self.objects.pop(0)

    def _remove(self, o: dict[str, Any]) -> None:
        """Smaže objekt poruchy a počká, až zmizí. Neprojevenou poruchu drží finalizer Chaos Mesh: ten se odebere.
        Projevenou poruchu nikdy (finalizer hlídá, že se síť nebo proces opravdu obnoví)."""
        kind, name, ns = o["kind"], o["name"], o["namespace"]
        self.cluster.delete_chaos(kind, name, ns)
        gone = self._wait_until(lambda: not self.cluster.chaos_status(kind, name, ns)["exists"], DELETE_TIMEOUT_S)
        if gone is None and not o["injected"]:
            self.cluster.force_remove_finalizers(kind, name, ns)
            self._event("cleanup_forced", f"{name}: odebrán finalizer neprojevené poruchy")
        elif gone is None:
            self._event("cleanup_pending", f"{name} čeká na obnovu v Chaos Mesh")

    def _uncordon(self) -> None:
        """Uncordon jen nodu s naší anotací (kdo ho mezitím převzal nebo vrátil, tomu do toho nesaháme)."""
        node = next((n for n in self.cluster.list_nodes() if n["name"] == self.node), None)
        if node is not None and (node.get("annotations") or {}).get(CORDON_ANNOTATION) == self.run_id:
            self.cluster.uncordon_node(self.node)
            self._event("node_uncordoned", self.node)
        else:
            self._event("uncordon_skipped", f"{self.node} nemá anotaci tohoto běhu")
        self.node = None

    def _cleanup(self) -> None:
        for o in list(self.objects):
            try:
                self._remove(o)
                self.objects.remove(o)
                self._event("cleanup", f"{o['name']} smazán")
            except Exception:  # noqa: BLE001
                self._event("cleanup_failed", f"{o['name']} se nepodařilo smazat, Chaos Mesh ho ukončí po {self.s['duration']}")
        if self.node:
            node = self.node
            try:
                self._uncordon()
            except Exception:  # noqa: BLE001
                self._event("cleanup_failed", f"{node}: uncordon selhal, proběhne při dalším běhu nebo startu chaos-check")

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
