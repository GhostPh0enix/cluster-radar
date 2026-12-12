import { useEffect, useState } from "react";
import {
  AlertTriangle, BellRing, BellOff, CheckCircle2, Flame, HeartPulse, Loader2, Play, ShieldAlert, Wrench, XCircle, Zap,
} from "lucide-react";

import { api, useApi } from "../api.js";
import { AgentChat, AskButton, useAgentChat } from "../chat.jsx";
import { fmtTime } from "../format.js";
import { PageHead, RunPicker, StatusIcon } from "../ui.jsx";

const PHASES = [
  { id: "preflight", label: "Předkontrola" },
  { id: "chaos", label: "Porucha", also: ["waiting_alert", "chaos_ending"] },
  { id: "recovery", label: "Obnova" },
  { id: "finished", label: "Hotovo" },
];
const CHECK_LABEL = {
  alert_rule_present: "Pravidlo alertu existuje",
  preflight_healthy: "Služba před poruchou v pořádku",
  chaos_injected: "Porucha se projevila",
  alert_fired: "Alert přišel",
  service_recovered: "Služba se obnovila",
  alert_resolved: "Alert zmizel",
};
const EVENT = {
  preflight: { icon: Wrench, label: "Předkontrola" },
  chaos_started: { icon: Flame, label: "Porucha spuštěna" },
  alert_fired: { icon: BellRing, label: "Alert přišel" },
  alert_missing: { icon: BellOff, label: "Alert nepřišel" },
  chaos_ended: { icon: Zap, label: "Porucha ukončena" },
  service_recovered: { icon: HeartPulse, label: "Služba obnovena" },
  alert_resolved: { icon: CheckCircle2, label: "Alert zmizel" },
  cleanup: { icon: Wrench, label: "Úklid" },
  cleanup_forced: { icon: Wrench, label: "Úklid (finalizer)" },
  cleanup_pending: { icon: Wrench, label: "Úklid čeká" },
  chaos_failed: { icon: XCircle, label: "Porucha se neprojevila" },
  error: { icon: XCircle, label: "Chyba" },
};

function phaseIndex(phase) {
  return PHASES.findIndex((p) => p.id === phase || (p.also || []).includes(phase));
}

function Stepper({ phase }) {
  const idx = phaseIndex(phase);
  return (
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
      {PHASES.map((p, i) => (
        <span key={p.id} className={`pill ${i < idx ? "pass" : i === idx ? (phase === "finished" ? "pass" : "running") : ""}`}>
          {i === idx && phase !== "finished" ? <Loader2 className="spin" /> : i < idx || phase === "finished" ? <CheckCircle2 /> : null}
          {p.label}
        </span>
      ))}
    </div>
  );
}

function RunDetail({ run }) {
  const st = run.live || run.result || {};
  const scenario = st.scenario || {};
  const done = run.status !== "running";
  const tl = st.timeline || [];
  const t0 = tl.find((e) => e.event === "chaos_started")?.offset_s;
  const t1 = tl.find((e) => e.event === "alert_fired")?.offset_s;
  const alertAfter = t0 != null && t1 != null ? Math.round(t1 - t0) : null;
  return (
    <div className="card">
      <div className="card-head" style={{ alignItems: "flex-start" }}>
        <div>
          <div className="muted">{scenario.id} · {scenario.title || "Běh"} · {fmtTime(run.started_at)}</div>
          <div className="root-cause" style={{ color: done ? (st.result === "pass" ? "var(--ok)" : "var(--fail)") : undefined }}>
            {!done ? "Probíhá…" : run.status === "error" ? "Chyba běhu"
              : st.result === "pass" ? `Alert přišel${alertAfter != null ? ` za ${alertAfter} s` : ""}` : "Alert nepřišel"}
          </div>
        </div>
        {done && st.matches_expectation != null ? (
          <span className={`pill ${st.matches_expectation ? "pass" : "warn"}`} title="Výsledek oproti očekávání scénáře">
            {st.matches_expectation ? "Podle očekávání" : "Proti očekávání"}
          </span>
        ) : null}
      </div>
      <div className="card-body stack">
        {!done ? <Stepper phase={st.phase} /> : null}
        {run.error ? <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{run.error}</span></div> : null}
        <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div>
            <h3>Průběh</h3>
            <ol className="timeline">
              {(st.timeline || []).map((e, i) => {
                const meta = EVENT[e.event] || { icon: Zap, label: e.event };
                const Icon = meta.icon;
                return (
                  <li key={i}>
                    <span className="n" style={e.event === "alert_missing" || e.event === "error" ? { background: "var(--fail-bg)", color: "var(--fail)" } : null}>
                      <Icon size={14} />
                    </span>
                    <div>
                      <b style={{ color: "var(--ink-strong)" }}>{meta.label}</b> <span className="muted mono">+{e.offset_s} s</span>
                      <div className="faint">{e.detail}</div>
                    </div>
                  </li>
                );
              })}
              {!done ? <li><span className="n"><Loader2 size={14} className="spin" /></span><div className="muted">Čekám…</div></li> : null}
            </ol>
          </div>
          <div>
            <h3>Kontroly</h3>
            {(st.findings || []).map((f) => (
              <div className="status-row" key={f.check} title={f.message}>
                <StatusIcon status={f.status} />
                <div className="grow">{CHECK_LABEL[f.check] || f.check}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Chaos() {
  const { data: scenarios, error: scnError } = useApi("/chaos/scenarios");
  const { data: runs, reload } = useApi("/chaos/runs");
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const chat = useAgentChat();

  useEffect(() => {
    if (!selectedId && runs?.length) setSelectedId(runs[0].id);
  }, [runs, selectedId]);

  useEffect(() => {
    if (!selectedId) return undefined;
    let alive = true;
    let timer;
    const load = async () => {
      try {
        const r = await api(`/chaos/runs/${selectedId}`);
        if (!alive) return;
        setRun(r);
        if (r.status === "running") timer = setTimeout(load, 3000);
        else reload();
      } catch (e) { if (alive) setError(e.message); }
    };
    load();
    return () => { alive = false; clearTimeout(timer); };
  }, [selectedId, reload]);

  const busy = runs?.some((r) => r.status === "running");
  // Kontext pro agenta: vybraný běh (scénář, výsledek, očekávaný alert).
  const st = run ? run.live || run.result || {} : null;
  const context = st ? {
    scenario: st.scenario?.id, title: st.scenario?.title, kind: st.scenario?.kind, alert: st.scenario?.expected_alert,
    status: run.status, result: st.result ?? null, matches_expectation: st.matches_expectation ?? null,
  } : { scenarios: (scenarios || []).map((s) => s.id) };
  const examples = st?.result === "fail"
    ? [`Proč u ${st.scenario?.id || "testu"} nepřišel alert?`, "Všimneme si, když spadne aplikace?"]
    : ["Všimneme si, když spadne aplikace?", "Proč nepřišel alert u K4?"];

  async function start(s) {
    const ok = window.confirm(
      `Spustit poruchu ${s.id} (${s.kind}) na scn-chaos/podinfo na ${s.duration}? Služba po tu dobu nebude fungovat. Celý běh trvá ~6–8 min.`,
    );
    if (!ok) return;
    setError(null);
    try {
      const r = await api("/chaos/runs", { method: "POST", body: { scenario: s.id } });
      setSelectedId(r.id);
      reload();
    } catch (e) { setError(e.message); }
  }

  return (
    <>
      <PageHead
        title="Porucha"
        info="Vyvolá řízený výpadek testovací služby scn-chaos/podinfo (Chaos Mesh) a ověří, že přišel očekávaný alert a služba se obnovila. Některé scénáře záměrně ukazují slepé místo, kde alert chybí. Celý běh trvá 6–8 min."
      >
        <AskButton onClick={() => chat.open()} />
        <RunPicker
          runs={runs} selectedId={selectedId} onSelect={setSelectedId}
          describe={(r) => `${r.scenario || "…"} · ${r.status === "running" ? "běží" : r.result_status === "pass" ? "alert přišel" : r.result_status === "fail" ? "slepé místo" : "chyba"}`}
        />
      </PageHead>

      {error || scnError ? <div className="banner warn"><AlertTriangle /><span className="grow">{error || scnError}</span></div> : null}

      <div className="grid-3" style={{ marginBottom: 16 }}>
        {(scenarios || []).map((s) => (
          <div className="card card-pad scenario-card" key={s.id} title={`${s.description}\n\nPorucha: ${s.kind} · ${s.duration}\nAlert: ${s.expected_alert}`}>
            <div className="row-title">
              <span className="mono faint">{s.id}</span>
              <h2 style={{ flex: 1 }}>{s.title}</h2>
            </div>
            <div className="row-title">
              <span className={`tag ${s.expected_result === "pass" ? "ok" : "fail"}`}>
                {s.expected_result === "pass" ? <BellRing size={13} /> : <ShieldAlert size={13} />}
                {s.expected_result === "pass" ? "Alert má přijít" : "Slepé místo"}
              </span>
              <span className="faint">{s.duration}</span>
              <button className="btn btn-sm" style={{ marginLeft: "auto" }} disabled={busy} onClick={() => start(s)}>
                <Play /> Spustit
              </button>
            </div>
          </div>
        ))}
        {!scenarios && !scnError ? <div className="empty"><Loader2 className="spin" /></div> : null}
      </div>

      {run ? <RunDetail run={run} /> : <div className="card empty"><Flame /><div>Zatím žádný běh.</div></div>}

      <AgentChat chat={chat} page="porucha" context={context} examples={examples} />
    </>
  );
}
