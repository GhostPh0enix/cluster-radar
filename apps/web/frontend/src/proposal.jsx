// Test řízené poruchy navržený agentem (spec 61): karta v chatu, validace přes chaos-check, Uložit / Spustit / Upravit.
import { useEffect, useRef, useState } from "react";
import { AlertTriangle, BellRing, Check, ChevronDown, ChevronRight, FlaskConical, Loader2, Play, Save, ShieldAlert } from "lucide-react";

import { api } from "./api.js";
import { StatusIcon } from "./ui.jsx";

// Kam porucha míří: namespace/služby, u NodeFailure node (auto → vybraný z plánu).
export function targetText(s, plan) {
  const t = s?.target;
  if (!t) return "";
  if (s.kind === "NodeFailure") {
    const node = t.node === "auto" ? `auto → ${plan?.node || "?"}` : t.node || plan?.node || "?";
    return `node ${node} · ${t.namespace}`;
  }
  return `${t.namespace}/${(t.services || []).join(", ")}`;
}

export function ExpectTag({ result }) {
  const pass = result !== "fail";
  return (
    <span className={`tag ${pass ? "ok" : "fail"}`} title="Čekaný výsledek">
      {pass ? <BellRing size={13} /> : <ShieldAlert size={13} />}
      {pass ? "Alert má přijít" : "Slepé místo"}
    </span>
  );
}

// Bez polí, která přidal web (seznam testů), aby šel scénář poslat do validate.
export function cleanScenario(s) {
  const { last_run, saved, created_at, ...rest } = s || {}; // eslint-disable-line no-unused-vars
  return rest;
}

export function confirmText(s, plan, warnings = []) {
  const lines = [
    `Spustit ${s.id ? `${s.id} ` : ""}„${s.title}“?`,
    "",
    `${s.kind} · ${s.duration} · ${targetText(s, plan)}${plan?.pods != null ? ` · ${plan.pods} podů` : ""}`,
    `Alert ${s.expected_alert}: ${s.expected_result === "fail" ? "čekáme slepé místo" : "má přijít"}`,
    ...warnings.map((w) => `! ${w}`),
    "",
    "Služby po dobu poruchy nebudou fungovat. Celý běh trvá několik minut.",
  ];
  return lines.join("\n");
}

export function ProposalCard({ proposal, actions }) {
  const key = JSON.stringify(proposal);
  const [scenario, setScenario] = useState(proposal);
  const [check, setCheck] = useState(null); // {warnings, plan}
  const [problem, setProblem] = useState(null); // chyby validace
  const [checking, setChecking] = useState(false);
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState(() => JSON.stringify(proposal, null, 2));
  const [saved, setSaved] = useState(null);
  const [started, setStarted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const touched = useRef(false);

  async function validate(s) {
    setChecking(true);
    setProblem(null);
    try {
      const r = await api("/chaos/validate", { method: "POST", body: { scenario: s } });
      setCheck(r);
      setScenario(r.scenario || s);
      if (!touched.current) setText(JSON.stringify(r.scenario || s, null, 2));
      return r;
    } catch (e) {
      setCheck(null);
      setProblem(e.message);
      return null;
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => { validate(proposal); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  async function revalidate() {
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch (e) {
      setProblem(`Neplatný JSON: ${e.message}`);
      return;
    }
    if (await validate(parsed)) {
      setSaved(null);
      setStarted(false);
    }
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const r = await api("/chaos/scenarios", { method: "POST", body: { scenario } });
      setSaved(r.id);
      actions?.onSaved?.(r);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function run() {
    const v = await validate(scenario); // před spuštěním vždy validate (spec 61)
    if (!v || !window.confirm(confirmText(v.scenario || scenario, v.plan, v.warnings))) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api("/chaos/runs", { method: "POST", body: { scenario: saved || v.scenario || scenario } });
      setStarted(true);
      actions?.onStarted?.(r.id);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  const s = scenario || {};
  const plan = check?.plan;
  return (
    <div className="diag proposal">
      <div className="diag-head">
        <FlaskConical className="proposal-icon" />
        <span className="diag-title grow">{s.title || "Návrh testu"}</span>
        {checking ? <StatusIcon status="running" title="Ověřuji" /> : <StatusIcon status={problem ? "fail" : check ? "pass" : "skip"} title={problem ? "Neprošlo validací" : "Prošlo validací"} />}
      </div>
      <div className="facts sm">
        <span className="muted">Porucha</span><span>{s.kind} · {s.duration}</span>
        <span className="muted">{s.kind === "NodeFailure" ? "Node" : "Cíl"}</span><span className="mono">{targetText(s, plan)}</span>
        {plan?.pods != null ? <><span className="muted">Dopad</span><span>{plan.pods} podů</span></> : null}
        <span className="muted">Alert</span><span className="mono">{s.expected_alert}</span>
        <span className="muted">Čekáme</span><span><ExpectTag result={s.expected_result} /></span>
      </div>
      {(check?.warnings || []).map((w) => (
        <div key={w} className="note warn"><AlertTriangle /><span>{w}</span></div>
      ))}
      {problem ? <div className="note fail"><AlertTriangle /><span>{problem}</span></div> : null}
      {error ? <div className="note fail"><AlertTriangle /><span>{error}</span></div> : null}
      <div className="row-title" style={{ flexWrap: "wrap", gap: 8 }}>
        <button className="btn btn-sm" onClick={save} disabled={busy || checking || !!problem || !!saved} title="Uložit mezi testy">
          {saved ? <Check /> : <Save />} {saved ? `Uloženo ${saved}` : "Uložit"}
        </button>
        <button className="btn btn-sm btn-primary" onClick={run} disabled={busy || checking || !!problem || started}>
          {busy ? <Loader2 className="spin" /> : started ? <Check /> : <Play />} {started ? "Spuštěno" : "Spustit"}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => setEdit(!edit)} aria-expanded={edit}>
          {edit ? <ChevronDown /> : <ChevronRight />} Upravit
        </button>
      </div>
      {edit ? (
        <div className="stack" style={{ gap: 8 }}>
          <textarea
            className="textarea mono json-edit" rows={14} spellCheck={false} aria-label="Scénář (JSON)" value={text}
            onChange={(e) => { touched.current = true; setText(e.target.value); }}
          />
          <div><button className="btn btn-sm" onClick={revalidate} disabled={checking}>Ověřit</button></div>
        </div>
      ) : null}
    </div>
  );
}
