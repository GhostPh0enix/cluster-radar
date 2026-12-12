import { Fragment, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Bot, ChevronDown, ChevronRight, ListChecks, Loader2, Play, ScanSearch } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { AgentChat, AskButton, useAgentChat } from "../chat.jsx";
import { DEMO_SERVICES } from "../scenarios.js";
import { Kpi, PageHead, RunPicker, StatusIcon, runSummary } from "../ui.jsx";

// Spec 30: kontroly v pevném pořadí.
const SC = [
  { id: "service_exists", short: "Service", label: "Service existuje" },
  { id: "endpoints_ready", short: "Endpointy", label: "Service má ready endpointy" },
  { id: "scrape_config_present", short: "Monitor", label: "Existuje ServiceMonitor / PodMonitor" },
  { id: "scrape_port_match", short: "Port", label: "Port monitoru existuje v Service" },
  { id: "selected_by_prometheus", short: "Výběr", label: "Prometheus monitor vybírá" },
  { id: "target_active", short: "Target", label: "Target je v Prometheu" },
  { id: "target_healthy", short: "Up", label: "Target je up" },
  { id: "series_present", short: "Data", label: "Chodí data (série)" },
];
// Popis problému, když kontrola neprojde (první červená = příčina).
const SC_PROBLEM = {
  service_exists: "Service neexistuje",
  endpoints_ready: "Service nemá endpointy",
  scrape_config_present: "Chybí ServiceMonitor",
  scrape_port_match: "Port monitoru nesedí",
  selected_by_prometheus: "Prometheus monitor nevybírá",
  target_active: "Target v Prometheu chybí",
  target_healthy: "Target je down",
  series_present: "Nechodí data",
};
// Výchozí seznam = demo prostředí (spec 32), měřicí sada S00–S10 jde vybrat čipem.
const DEMO_LIST = DEMO_SERVICES.map((s) => s.id).join("\n");
const SCENARIO_LIST = Array.from({ length: 11 }, (_, i) => `scn-${String(i).padStart(2, "0")}/podinfo`).join("\n");
const DEFAULT_EXAMPLES = ["Proč checkout nedává metriky?", "Proč payments nedává metriky?"];

function ServiceRows({ s, open, onToggle, onAsk }) {
  return (
    <Fragment>
      <tr className={`clickable row-${s.status}`} onClick={onToggle}>
        <td>
          <div className="row-title">
            {open ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />}
            <StatusIcon status={s.status} />
            <span className="nowrap"><span className="faint">{s.namespace}/</span><span className="host">{s.service}</span></span>
          </div>
        </td>
        {SC.map((c) => <td className="center" key={c.id}><StatusIcon status={s.checks?.[c.id]} title={c.label} /></td>)}
        <td className="problem">{s.first_problem ? SC_PROBLEM[s.first_problem] : null}</td>
        <td onClick={(e) => e.stopPropagation()} className="num">
          {s.status !== "pass" ? (
            <button className="btn btn-sm" onClick={() => onAsk(s)} title="Zjistit příčinu agentem">
              <Bot /> Proč?
            </button>
          ) : null}
        </td>
      </tr>
      {open ? (
        <tr className="detail-row">
          <td colSpan={SC.length + 3}>
            {(s.findings || []).map((f) => (
              <div className="finding" key={f.check}>
                <div><StatusIcon status={f.status} /> <b>{SC.find((c) => c.id === f.check)?.short || f.check}</b></div>
                <div>
                  <div>{f.message}</div>
                  {(f.evidence || []).map((e, i) => (
                    <div key={i} className="mono faint" style={{ marginTop: 3 }}>[{e.source}] {e.query} → {e.result}</div>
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
  const [text, setText] = useState(DEMO_LIST);
  const chat = useAgentChat();
  const [editing, setEditing] = useState(false);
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
      setEditing(false);
      if (finished.error) setError(finished.error);
      reloadRuns();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  // „Proč?“ jde dál na měřeného agenta scrape-investigator (spec 51) a rovnou se odešle.
  const ask = (s) => navigate(`/moduly/diagnostika-metrik?agent=scrape-investigator&send=1&q=${encodeURIComponent(
    `Ze služby ${s.service} v namespace ${s.namespace} nechodí metriky. Proč?`)}`);
  const services = run?.result?.services || [];
  const count = (st) => services.filter((s) => st.includes(s.status)).length;
  const lines = text.split("\n").filter((l) => l.trim() && !l.trim().startsWith("#")).length;
  const noVerify = count(["error"]);
  const failing = services.filter((s) => s.status !== "pass");
  const context = {
    services: services.slice(0, 30).map((s) => ({ service: `${s.namespace}/${s.service}`, status: s.status, problem: s.first_problem })),
  };
  const examples = failing.slice(0, 3).map((s) => `Proč ${s.service} nedává metriky?`);

  return (
    <>
      <PageHead
        title="Sběr metrik"
        info="Porovná seznam služeb, ze kterých mají chodit metriky, se skutečným stavem v Prometheu. Kontroly jdou zleva doprava (Service → … → data), první červená je příčina. „Proč?“ pošle službu AI agentovi. Bez AI."
      >
        <AskButton onClick={() => chat.open()} />
        <button className={`btn ${editing ? "on" : ""}`} onClick={() => setEditing(!editing)}>
          <ListChecks /> Služby ({lines})
        </button>
        <RunPicker runs={runs} selectedId={selectedId} onSelect={setSelectedId} describe={runSummary} />
        <button className="btn btn-primary" onClick={start} disabled={busy || !lines}>
          {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Zkontrolovat"}
        </button>
      </PageHead>

      {status && status.scrape_check === false ? (
        <div className="banner warn"><AlertTriangle /><span className="grow">scrape-check není dostupný.</span></div>
      ) : null}
      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      {editing ? (
        <div className="card card-pad stack" style={{ gap: 10, marginBottom: 16 }}>
          <textarea
            className="textarea mono" style={{ minHeight: 150 }} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="namespace/service (na řádek, nebo CSV namespace,service; max 50)" aria-label="Služby"
          />
          <div className="chips">
            <button className="chip" onClick={() => setText(DEMO_LIST)}>Demo prostředí</button>
            <button className="chip" onClick={() => setText(SCENARIO_LIST)}>Měřicí sada S00–S10</button>
            <button className="chip" onClick={() => setText("")}>Vymazat</button>
          </div>
        </div>
      ) : null}

      <div className="kpis">
        <Kpi label="Sbírá se" value={count(["pass"])} />
        <Kpi label="Nesbírá se" value={count(["fail", "warn"])} tone="fail" />
        {noVerify ? <Kpi label="Nešlo ověřit" value={noVerify} tone="warn" /> : null}
      </div>

      <div className="card" style={{ overflow: "hidden" }}>
        {services.length ? (
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Služba</th>
                  {SC.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
                  <th>Příčina</th><th />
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
          <div className="empty"><ScanSearch /><div>{runs ? "Zatím bez kontroly." : "Načítám…"}</div></div>
        )}
      </div>

      <AgentChat chat={chat} page="metriky" context={context} examples={examples.length ? examples : DEFAULT_EXAMPLES} />
    </>
  );
}
