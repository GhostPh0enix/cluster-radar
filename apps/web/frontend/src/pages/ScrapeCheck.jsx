import { Fragment, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, ListChecks, Loader2, Minus, Play, ScanSearch, Sparkles, XCircle,
} from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { STATUS, fmtTime } from "../format.js";

// Spec 30: kontroly v pevném pořadí.
const SC = [
  { id: "service_exists", short: "SC1", label: "Service existuje" },
  { id: "endpoints_ready", short: "SC2", label: "Service má ready endpointy" },
  { id: "scrape_config_present", short: "SC3", label: "Existuje ServiceMonitor / PodMonitor" },
  { id: "scrape_port_match", short: "SC4", label: "Port monitoru existuje v Service" },
  { id: "selected_by_prometheus", short: "SC5", label: "Prometheus monitor vybírá" },
  { id: "target_active", short: "SC6", label: "Target je v Prometheu" },
  { id: "target_healthy", short: "SC7", label: "Target je up" },
  { id: "series_present", short: "SC8", label: "Chodí data (série)" },
];
const SC_LABEL = Object.fromEntries(SC.map((c) => [c.id, `${c.short} ${c.label}`]));
const STATE = { pass: "Sbírá se", warn: "Varování", fail: "Nesbírá se", error: "Nešlo ověřit" };
const ICON = { pass: CheckCircle2, warn: AlertTriangle, fail: XCircle, error: XCircle, skip: Minus };
const SCENARIO_LIST = ["# Scénáře S00–S10 (namespace/service)",
  ...Array.from({ length: 11 }, (_, i) => `scn-${String(i).padStart(2, "0")}/podinfo`)].join("\n");

function CheckIcon({ status }) {
  const Icon = ICON[status] || Minus;
  return <span className={`check-icon ${status || "skip"}`} title={STATUS[status] || "–"}><Icon /></span>;
}

function Kpi({ label, value, icon: Icon, cls = "", hint }) {
  return (
    <div className="card card-pad">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div className="muted" style={{ fontWeight: 600 }}>{label}</div>
        <div className={`kpi-icon ${cls}`}><Icon /></div>
      </div>
      <div className="big" style={{ marginTop: 6 }}>{value}</div>
      {hint ? <div className="muted" style={{ fontSize: 12.5, marginTop: 4 }}>{hint}</div> : null}
    </div>
  );
}

function ServiceRows({ s, open, onToggle, onAsk }) {
  return (
    <Fragment>
      <tr className="clickable" onClick={onToggle}>
        <td>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {open ? <ChevronDown size={16} className="muted" /> : <ChevronRight size={16} className="muted" />}
            <div>
              <div className="host">{s.service}</div>
              <div className="muted" style={{ fontSize: 12.5 }}>{s.namespace}</div>
            </div>
          </div>
        </td>
        <td><span className={`pill ${s.status}`} style={{ whiteSpace: "nowrap" }}>{STATE[s.status] || STATUS[s.status]}</span></td>
        {SC.map((c) => <td className="center" key={c.id}><CheckIcon status={s.checks?.[c.id]} /></td>)}
        <td style={{ minWidth: 300 }}>
          {s.first_problem ? <div style={{ fontWeight: 600, color: "var(--ink-strong)" }}>{SC_LABEL[s.first_problem]}</div> : null}
          <div className="muted" style={{ fontSize: 12.5 }}>{s.message}</div>
        </td>
        <td onClick={(e) => e.stopPropagation()}>
          {s.status !== "pass" ? (
            <button className="btn" style={{ height: 32, padding: "0 10px" }} onClick={() => onAsk(s)} title="Najít příčinu agentem">
              <Sparkles /> Proč?
            </button>
          ) : null}
        </td>
      </tr>
      {open ? (
        <tr className="detail-row">
          <td colSpan={12}>
            {(s.findings || []).map((f) => (
              <div className="finding" key={f.check}>
                <div><span className={`pill ${f.status}`}>{SC.find((c) => c.id === f.check)?.short || f.check}</span></div>
                <div>
                  <div style={{ color: "var(--ink-strong)", fontWeight: 500 }}>{f.message}</div>
                  {(f.evidence || []).map((e, i) => (
                    <div key={i} className="mono muted" style={{ marginTop: 3 }}>[{e.source}] {e.query} → {e.result}</div>
                  ))}
                </div>
              </div>
            ))}
            {!s.findings?.length ? <div className="muted">{s.message}</div> : null}
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

export default function ScrapeCheck() {
  const navigate = useNavigate();
  const { data: runs, reload: reloadRuns } = useApi("/runs?module=scrape-check");
  const { data: status } = useApi("/status");
  const [text, setText] = useState(SCENARIO_LIST);
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  useEffect(() => {
    if (!selectedId && runs?.length) setSelectedId((runs.find((r) => r.status === "done") || runs[0]).id);
  }, [runs, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api(`/runs/${selectedId}`).then(setRun).catch((e) => setError(e.message));
  }, [selectedId]);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const { run_id: id } = await api("/runs/scrape-check", { method: "POST", body: { services: text } });
      reloadRuns();
      const finished = await pollUntilDone(`/runs/${id}`);
      setSelectedId(id);
      setRun(finished);
      if (finished.error) setError(finished.error);
      reloadRuns();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const ask = (s) => navigate(`/moduly/diagnostika-metrik?q=${encodeURIComponent(
    `Ze služby ${s.service} v namespace ${s.namespace} nechodí metriky. Proč?`)}`);
  const services = run?.result?.services || [];
  const count = (st) => services.filter((s) => st.includes(s.status)).length;
  const lines = text.split("\n").filter((l) => l.trim() && !l.trim().startsWith("#")).length;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Modul 2 · bez AI</div>
          <h1>Kontrola sběru metrik</h1>
          <p className="lead">
            Seznam služeb, ze kterých mají chodit metriky, porovná se skutečným stavem v Prometheu. Ukáže i služby,
            které v Prometheu úplně chybí.
          </p>
        </div>
      </div>

      {status && status.scrape_check === false ? (
        <div className="banner warn">
          <AlertTriangle />
          <span className="grow">Porovnávač scrape-check zatím není nasazený (spec 30). Kontrola skončí chybou u každé služby.</span>
        </div>
      ) : null}
      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="grid-2" style={{ gridTemplateColumns: "minmax(0, 3fr) minmax(0, 1fr)", marginBottom: 16 }}>
        <div className="card card-pad stack" style={{ gap: 12 }}>
          <div className="field">
            <label htmlFor="svc">Očekávané služby</label>
            <textarea id="svc" className="textarea mono" style={{ minHeight: 150 }} value={text} onChange={(e) => setText(e.target.value)} />
            <span className="hint">Na řádek <code>namespace/service</code>, nebo CSV <code>namespace,service</code>. Řádky s # se přeskočí. Nejvýš 50 služeb.</span>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <button className="chip" onClick={() => setText(SCENARIO_LIST)}>Scénáře S00–S10</button>
            <button className="chip" onClick={() => setText("")}>Vymazat</button>
            <span className="muted" style={{ fontSize: 12.5 }}>{lines} služeb</span>
            <button className="btn btn-primary" style={{ marginLeft: "auto" }} onClick={start} disabled={busy || !lines}>
              {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Zkontrolovat"}
            </button>
          </div>
        </div>
        <div className="card">
          <div className="card-head"><h2>Historie</h2></div>
          <ul className="list">
            {(runs || []).slice(0, 8).map((r) => {
              const s = r.summary || {};
              return (
                <li key={r.id} className={`list-item clickable ${r.id === selectedId ? "selected" : ""}`}
                    onClick={() => r.status !== "running" && setSelectedId(r.id)}>
                  <div className="grow">
                    <div className="title" style={{ fontSize: 13 }}>{fmtTime(r.started_at)}</div>
                    <div className="meta">{(s.pass || 0) + (s.warn || 0) + (s.fail || 0) + (s.error || 0)} služeb</div>
                  </div>
                  {r.status === "running" ? <span className="pill running"><Loader2 className="spin" /></span>
                    : r.status === "error" ? <span className="pill error">Chyba</span>
                      : s.fail || s.error ? <span className="pill fail">{(s.fail || 0) + (s.error || 0)}</span>
                        : <span className="pill pass">OK</span>}
                </li>
              );
            })}
            {runs && !runs.length ? <li className="empty">Žádné kontroly.</li> : null}
          </ul>
        </div>
      </div>

      <div className="grid-4" style={{ marginBottom: 16 }}>
        <Kpi label="Služby" value={services.length} icon={ListChecks} cls="info" hint={run ? `Kontrola ${fmtTime(run.started_at)}` : "–"} />
        <Kpi label="Metriky se sbírají" value={count(["pass"])} icon={CheckCircle2} hint="SC1–SC8 prošly" />
        <Kpi label="Slepá místa" value={count(["fail", "warn"])} icon={XCircle} cls="fail" hint="Data chybí nebo nechodí" />
        <Kpi label="Nešlo ověřit" value={count(["error"])} icon={AlertTriangle} cls="warn" hint="Chyba porovnávače" />
      </div>

      <div className="card" style={{ overflow: "hidden" }}>
        <div className="card-head">
          <h2>Výsledek</h2>
          <span className="sub">Klikněte na řádek pro důkazy. „Proč?“ pošle službu agentovi.</span>
        </div>
        {services.length ? (
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Služba</th><th>Stav</th>
                  {SC.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
                  <th>První problém</th><th />
                </tr>
              </thead>
              <tbody>
                {services.map((s) => {
                  const key = `${s.namespace}/${s.service}`;
                  return (
                    <ServiceRows key={key} s={s} open={!!open[key]} onAsk={ask}
                                 onToggle={() => setOpen((o) => ({ ...o, [key]: !o[key] }))} />
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty"><ScanSearch /><div>{runs ? "Zadejte služby a spusťte kontrolu." : "Načítám…"}</div></div>
        )}
      </div>
    </>
  );
}
