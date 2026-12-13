import { useEffect, useState } from "react";
import {
  AlertTriangle, BellRing, BellOff, CheckCircle2, Flame, HeartPulse, Loader2, Play, Plus, Server, ServerOff, Trash2,
  Wrench, XCircle, Zap,
} from "lucide-react";

import { api, useApi } from "../api.js";
import { AgentChat, AskButton, useAgentChat } from "../chat.jsx";
import { ago, fmtTime } from "../format.js";
import { ExpectTag, cleanScenario, confirmText, targetText } from "../proposal.jsx";
import { PageHead, RunPicker, StatusIcon } from "../ui.jsx";

// Čipy pro „Nový test“ (spec 61): agent navrhne scénář, karta návrhu je v chatu.
const NEW_TEST_EXAMPLES = [
  "Otestuj, jestli si všimneme, když spadne storefront",
  "Co když vypadne worker se službami orders?",
  "Co když se přetíží CPU u orders-api?",
];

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
  node_cordoned: { icon: ServerOff, label: "Node vyřazen (cordon)" },
  chaos_started: { icon: Flame, label: "Porucha spuštěna" },
  alert_fired: { icon: BellRing, label: "Alert přišel" },
  alert_missing: { icon: BellOff, label: "Alert nepřišel" },
  chaos_ended: { icon: Zap, label: "Porucha ukončena" },
  node_uncordoned: { icon: Server, label: "Node vrácen (uncordon)" },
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
  const node = st.node || st.plan?.node || (scenario.kind === "NodeFailure" ? scenario.target?.node : null);
  const where = targetText(scenario, { node });
  return (
    <div className="card">
      <div className="card-head" style={{ alignItems: "flex-start" }}>
        <div>
          <div className="muted">{scenario.id} · {scenario.title || "Běh"} · {fmtTime(run.started_at)}</div>
          <div className="root-cause" style={{ color: done ? (st.result === "pass" ? "var(--ok)" : "var(--fail)") : undefined }}>
            {!done ? "Probíhá…" : run.status === "error" ? "Chyba běhu"
              : st.result === "pass" ? `Alert přišel${alertAfter != null ? ` za ${alertAfter} s` : ""}` : "Alert nepřišel"}
          </div>
          {scenario.kind ? (
            <div className="row-title muted" style={{ marginTop: 4, gap: 6 }}>
              {node ? <ServerOff size={15} /> : null}
              <span>{scenario.kind} · {scenario.duration}</span>
              {where ? <span className="mono">· {where}</span> : null}
              {scenario.expected_alert ? <span className="mono">· {scenario.expected_alert}</span> : null}
            </div>
          ) : null}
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

// Poslední výsledek testu v seznamu: ikona + krátký text, klik otevře detail běhu.
function LastRun({ r, onOpen }) {
  if (!r) return <span className="last faint">–</span>;
  const [status, text] = r.status === "running" ? ["running", "běží"]
    : r.status === "error" ? ["error", "chyba"]
      : r.result === "pass" ? ["pass", `alert za ${r.alert_after_s ?? "?"} s`] : ["fail", "slepé místo"];
  const expect = r.matches_expectation == null ? "" : r.matches_expectation ? " · podle očekávání" : " · proti očekávání";
  return (
    <button className="btn btn-ghost btn-sm last" onClick={() => onOpen(r.id)} title={`${fmtTime(r.started_at)}${expect}`}>
      <StatusIcon status={status} /> <span>{text}</span> <span className="faint">{ago(r.started_at)}</span>
    </button>
  );
}

export default function Chaos() {
  const { data: scenarios, error: scnError, reload: reloadScenarios } = useApi("/chaos/scenarios");
  const { data: runs, reload } = useApi("/chaos/runs");
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const [mode, setMode] = useState("ask"); // ask = Zeptat se, new = Nový test
  const [showBuiltin, setShowBuiltin] = useState(false);
  const { data: profile } = useApi("/profile");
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
        else { reload(); reloadScenarios(); }
      } catch (e) { if (alive) setError(e.message); }
    };
    load();
    return () => { alive = false; clearTimeout(timer); };
  }, [selectedId, reload, reloadScenarios]);

  const busy = runs?.some((r) => r.status === "running");
  const cleanMode = profile?.active && profile.active !== "ukazka";
  const builtin = (scenarios || []).filter((s) => !s.saved);
  const visible = cleanMode && !showBuiltin ? (scenarios || []).filter((s) => s.saved) : (scenarios || []);
  // Kontext pro agenta: vybraný běh (scénář, výsledek, očekávaný alert), u nového testu seznam testů.
  const st = run ? run.live || run.result || {} : null;
  const tests = (scenarios || []).map((s) => s.id);
  const context = mode === "new" ? { tests } : st ? {
    scenario: st.scenario?.id, title: st.scenario?.title, kind: st.scenario?.kind, alert: st.scenario?.expected_alert,
    target: st.scenario?.target, node: st.node ?? null,
    status: run.status, result: st.result ?? null, matches_expectation: st.matches_expectation ?? null,
  } : { tests };
  const examples = mode === "new" ? NEW_TEST_EXAMPLES : st?.result === "fail"
    ? [`Proč u ${st.scenario?.id || "testu"} nepřišel alert?`, "Všimneme si, když spadne aplikace?"]
    : ["Všimneme si, když spadne aplikace?", "Proč nepřišel alert u K4?"];

  const started = (id) => {
    setSelectedId(id);
    reload();
    reloadScenarios();
  };

  async function start(s) {
    setError(null);
    let check = null;
    if (s.target) {
      try {
        check = await api("/chaos/validate", { method: "POST", body: { scenario: cleanScenario(s) } });
      } catch (e) { setError(`${s.id}: ${e.message}`); return; }
    }
    if (!window.confirm(confirmText(s, check?.plan, check?.warnings))) return;
    try {
      const r = await api("/chaos/runs", { method: "POST", body: { scenario: s.id } });
      started(r.id);
    } catch (e) { setError(e.message); }
  }

  async function remove(s) {
    if (!window.confirm(`Smazat test ${s.id} „${s.title}“? Proběhlé běhy zůstanou v historii.`)) return;
    try {
      await api(`/chaos/scenarios/${s.id}`, { method: "DELETE" });
      reloadScenarios();
    } catch (e) { setError(e.message); }
  }

  return (
    <>
      <PageHead
        title="Porucha"
        info="Vyvolá řízený výpadek služby v povoleném namespace (Chaos Mesh) nebo simulovaný výpadek workeru a ověří, že přišel očekávaný alert a služby se obnovily. Nový test navrhne agent podle toho, co chcete otestovat; vy ho uložíte nebo spustíte, agent sám nic nespouští. Některé testy záměrně hledají slepé místo, kde alert chybí. Běh trvá 5–10 min."
      >
        <button className="btn" onClick={() => { setMode("new"); chat.openNew(); }} title="Co chcete otestovat? Test navrhne agent.">
          <Plus /> Nový test
        </button>
        <AskButton onClick={() => { setMode("ask"); chat.open(); }} />
        <RunPicker
          runs={runs} selectedId={selectedId} onSelect={setSelectedId}
          describe={(r) => `${r.scenario || "…"} · ${r.status === "running" ? "běží" : r.result_status === "pass" ? "alert přišel" : r.result_status === "fail" ? "slepé místo" : "chyba"}`}
        />
      </PageHead>

      {error || scnError ? <div className="banner warn"><AlertTriangle /><span className="grow">{error || scnError}</span></div> : null}

      {/* Čistá data: vestavěné testy z clusteru schované, uživatel začíná od nuly (Nový test). */}
      <div className="card tests" style={{ marginBottom: 16 }}>
        {cleanMode && !visible.length ? (
          <div className="empty">
            <Flame />
            <div>Zatím žádný test. Popište, co chcete otestovat, a test navrhne agent.</div>
            <div className="row-title" style={{ justifyContent: "center", marginTop: 10 }}>
              <button className="btn btn-primary" onClick={() => { setMode("new"); chat.openNew(); }}><Plus /> Nový test</button>
              {builtin.length ? (
                <button className="btn btn-ghost btn-sm" onClick={() => setShowBuiltin(true)}>Vestavěné testy ({builtin.length})</button>
              ) : null}
            </div>
          </div>
        ) : null}
        <ul className="list">
          {visible.map((s) => (
            <li className="list-item" key={s.id} title={s.description || undefined}>
              <span className="sid mono faint">{s.id}</span>
              <div className="grow">
                <div className="title">{s.title}</div>
                <div className="meta">
                  {s.kind} · {s.duration}{targetText(s) ? ` · ${targetText(s)}` : ""}
                  {s.source === "agent" ? " · od agenta" : ""}
                </div>
              </div>
              <ExpectTag result={s.expected_result} />
              <LastRun r={s.last_run} onOpen={setSelectedId} />
              <button className="btn btn-sm" disabled={busy} onClick={() => start(s)}><Play /> Spustit</button>
              {s.saved ? (
                <button className="icon-btn sm" title="Smazat test" onClick={() => remove(s)}><Trash2 /></button>
              ) : <span style={{ width: 30, flex: "none" }} />}
            </li>
          ))}
        </ul>
        {!scenarios && !scnError ? <div className="empty"><Loader2 className="spin" /></div> : null}
      </div>

      {run ? <RunDetail run={run} /> : cleanMode ? null : <div className="card empty"><Flame /><div>Zatím žádný běh.</div></div>}

      <AgentChat
        chat={chat} page="porucha" context={context} examples={examples}
        placeholder={mode === "new" ? "Co chcete otestovat?" : undefined}
        actions={{ onSaved: () => reloadScenarios(), onStarted: started }}
      />
    </>
  );
}
