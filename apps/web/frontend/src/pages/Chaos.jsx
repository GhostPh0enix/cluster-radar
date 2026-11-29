import { useEffect, useState } from "react";
import {
  AlertTriangle, BellRing, BellOff, CheckCircle2, Flame, HeartPulse, Loader2, Play, ShieldAlert, Wrench, XCircle, Zap,
} from "lucide-react";

import { api, useApi } from "../api.js";
import { STATUS, fmtTime } from "../format.js";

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
  return (
    <div className="card">
      <div className="card-head" style={{ alignItems: "flex-start" }}>
        <div>
          <div className="eyebrow">{scenario.id} · {scenario.kind} · {scenario.duration}</div>
          <h2 style={{ marginTop: 4, fontSize: 18 }}>{scenario.title || "Běh"}</h2>
          <div className="muted" style={{ marginTop: 2 }}>Očekávaný alert <code>{scenario.expected_alert}</code> · {fmtTime(run.started_at)}</div>
        </div>
        <div className="chips" style={{ justifyContent: "flex-end" }}>
          {done && st.result ? <span className={`pill ${st.result}`}>{st.result === "pass" ? "Alerting funguje" : "Nalezeno slepé místo"}</span> : null}
          {done && st.matches_expectation != null ? (
            <span className={`pill ${st.matches_expectation ? "brand" : "warn"}`}>
              {st.matches_expectation ? "Odpovídá očekávání" : "Neodpovídá očekávání"}
            </span>
          ) : null}
          {run.status === "error" ? <span className="pill error">Chyba</span> : null}
        </div>
      </div>
      <div className="card-body stack">
        <Stepper phase={done ? "finished" : st.phase} />
        {run.error ? <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{run.error}</span></div> : null}
        <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div>
            <h2 style={{ fontSize: 14, marginBottom: 8 }}>Časová osa</h2>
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
                      <div className="muted" style={{ fontSize: 12.5 }}>{e.detail}</div>
                    </div>
                  </li>
                );
              })}
              {!done ? <li><span className="n"><Loader2 size={14} className="spin" /></span><div className="muted">Čekám…</div></li> : null}
            </ol>
          </div>
          <div>
            <h2 style={{ fontSize: 14, marginBottom: 8 }}>Kontroly</h2>
            {(st.findings || []).map((f) => (
              <div className="status-row" key={f.check}>
                <span className={`dot ${f.status === "pass" ? "ok" : f.status === "skip" ? "" : "fail"}`} />
                <div className="grow">
                  <div style={{ fontWeight: 600, color: "var(--ink-strong)" }}>{CHECK_LABEL[f.check] || f.check}</div>
                  <div className="muted" style={{ fontSize: 12.5 }}>{f.message}</div>
                </div>
                <span className={`pill ${f.status}`}>{STATUS[f.status]}</span>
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
      <div className="page-head">
        <div>
          <div className="eyebrow">Modul 3 · chaos engineering</div>
          <h1>Řízená porucha</h1>
          <p className="lead">
            Vyvolá výpadek testovací služby (Chaos Mesh) a ověří, že přišel očekávaný alert a služba se obnovila.
            Zkouška před neřízeným výpadkem. Porucha jde jen do namespace scn-chaos.
          </p>
        </div>
      </div>

      {error || scnError ? <div className="banner warn"><AlertTriangle /><span className="grow">{error || scnError}</span></div> : null}

      <div className="grid-3" style={{ marginBottom: 16 }}>
        {(scenarios || []).map((s) => (
          <div className="card card-pad stack" style={{ gap: 10 }} key={s.id}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="pill brand mono">{s.id}</span>
              <h2 style={{ flex: 1, fontSize: 15 }}>{s.title}</h2>
            </div>
            <div className="muted" style={{ fontSize: 12.5, minHeight: 50 }}>{s.description}</div>
            <div style={{ fontSize: 12.5 }}>
              <div><span className="muted">Porucha:</span> <code>{s.kind}</code> · {s.duration}</div>
              <div><span className="muted">Alert:</span> <code style={{ wordBreak: "break-all" }}>{s.expected_alert}</code></div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className={`pill ${s.expected_result === "pass" ? "pass" : "violet"}`}>
                {s.expected_result === "pass" ? <BellRing /> : <ShieldAlert />}
                {s.expected_result === "pass" ? "Alert má přijít" : "Ukáže slepé místo"}
              </span>
              <button className="btn" style={{ marginLeft: "auto", height: 32, padding: "0 10px" }} disabled={busy} onClick={() => start(s)}>
                <Play /> Spustit
              </button>
            </div>
          </div>
        ))}
        {!scenarios && !scnError ? <div className="empty"><Loader2 className="spin" /></div> : null}
      </div>

      <div className="grid-2" style={{ gridTemplateColumns: "minmax(0, 3fr) minmax(0, 1fr)" }}>
        {run ? <RunDetail run={run} /> : <div className="card empty"><Flame /><div>Zatím žádný běh. Vyberte scénář a spusťte poruchu.</div></div>}
        <div className="card" style={{ alignSelf: "start" }}>
          <div className="card-head"><h2>Historie</h2></div>
          <ul className="list">
            {(runs || []).map((r) => (
              <li key={r.id} className={`list-item clickable ${r.id === selectedId ? "selected" : ""}`} onClick={() => setSelectedId(r.id)}>
                <div className="grow">
                  <div className="title" style={{ fontSize: 13 }}>{r.scenario || "…"} · {fmtTime(r.started_at)}</div>
                  <div className="meta">{r.status === "running" ? "běží" : r.matches_expectation ? "odpovídá očekávání" : r.status === "error" ? "chyba" : "neodpovídá očekávání"}</div>
                </div>
                {r.status === "running" ? <span className="pill running"><Loader2 className="spin" /></span>
                  : <span className={`pill ${r.result_status || "error"}`}>{r.result_status === "pass" ? "OK" : r.result_status === "fail" ? "Slepé místo" : "Chyba"}</span>}
              </li>
            ))}
            {runs && !runs.length ? <li className="empty">Žádné běhy.</li> : null}
          </ul>
        </div>
      </div>
    </>
  );
}
