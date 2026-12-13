import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Bot, ChevronDown, ChevronRight, ListChecks, Loader2, Play, Plus, ScanSearch, X } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { AgentChat, AskButton, useAgentChat } from "../chat.jsx";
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
// Měřicí sada S00–S10 jde přidat čipem v panelu Služby.
const SCENARIO_LIST = Array.from({ length: 11 }, (_, i) => `scn-${String(i).padStart(2, "0")}/podinfo`);
const DEFAULT_EXAMPLES = ["Proč checkout nedává metriky?", "Proč payments nedává metriky?"];
const ORDER = { fail: 0, error: 0, warn: 1, pass: 2 };

function ServiceRows({ s, open, onToggle, onAsk }) {
  return (
    <Fragment>
      <tr className={`clickable row-${s.status || "skip"}`} onClick={onToggle}>
        <td>
          <div className="row-title">
            {open ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />}
            <StatusIcon status={s.status || "skip"} title={s.status ? undefined : "Nezkontrolováno"} />
            <span className="nowrap"><span className="faint">{s.namespace}/</span><span className="host">{s.service}</span></span>
          </div>
        </td>
        {SC.map((c) => <td className="center" key={c.id}><StatusIcon status={s.checks?.[c.id]} title={c.label} /></td>)}
        <td className="problem">{s.first_problem ? SC_PROBLEM[s.first_problem] : null}</td>
        <td onClick={(e) => e.stopPropagation()} className="num">
          {s.status && s.status !== "pass" ? (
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
            {!s.findings?.length ? <div className="muted">{s.message || "Zatím nezkontrolováno."}</div> : null}
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

function AddService({ onAdd, busy }) {
  const [value, setValue] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const list = value.split(/[\s,;]+/).filter(Boolean);
    if (!list.length) return;
    if (await onAdd(list)) setValue("");
  };
  return (
    <form className="add-host" onSubmit={submit}>
      <input className="input" placeholder="namespace/service" aria-label="Služba" value={value} onChange={(e) => setValue(e.target.value)} />
      <button className="btn" type="submit" disabled={busy || !value.trim()}><Plus /> Přidat</button>
    </form>
  );
}

// Řádek tabulky = sledovaná služba, výsledek z vybraného běhu (bez něj „nezkontrolováno“).
function serviceRow(w, result) {
  const s = (result?.services || []).find((x) => x.namespace === w.namespace && x.service === w.service);
  return s ? { ...s, source: w.source } : { ...w, status: null, checks: {}, first_problem: null, findings: [] };
}

export default function ScrapeCheck() {
  const navigate = useNavigate();
  const { data: runs, reload: reloadRuns } = useApi("/runs?module=scrape-check");
  const { data: watchedData, reload: reloadWatched } = useApi("/metrics/services");
  const { data: status } = useApi("/status");
  const chat = useAgentChat();
  const [editing, setEditing] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  useEffect(() => {
    if (!selectedId && runs?.length) setSelectedId((runs.find((r) => r.status === "done") || runs[0]).id);
  }, [runs, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api(`/runs/${selectedId}`).then(setRun).catch((e) => setError(e.message));
  }, [selectedId]);

  async function followRun(id) {
    setBusy(true);
    setError(null);
    try {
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

  // Kontrola jde přes sledované služby (spec 52).
  async function start() {
    try {
      const { run_id: id } = await api("/runs/scrape-check", { method: "POST" });
      await followRun(id);
    } catch (e) {
      setError(e.message);
    }
  }

  async function addServices(list) {
    setSaving(true);
    setError(null);
    try {
      await api("/metrics/services", { method: "POST", body: { services: list } });
      await reloadWatched();
      start();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function removeService(w) {
    try {
      await api(`/metrics/services/${encodeURIComponent(w.namespace)}/${encodeURIComponent(w.service)}`, { method: "DELETE" });
      reloadWatched();
    } catch (e) {
      setError(e.message);
    }
  }

  // Odpověď v chatu přidala službu do sledovaných: načíst seznam a ukázat její kontrolu.
  const followed = useRef(new Set());
  const onChat = useCallback((m) => {
    const items = (m?.auto_added || []).filter((a) => a.kind === "service");
    if (!items.length) return;
    reloadWatched();
    const next = items.find((a) => a.watched && a.run_id && !followed.current.has(a.run_id));
    if (next) {
      followed.current.add(next.run_id);
      followRun(next.run_id);
    }
  }, [reloadWatched]); // eslint-disable-line react-hooks/exhaustive-deps

  // „Proč?“ jde dál na měřeného agenta scrape-investigator (spec 51) a rovnou se odešle.
  const ask = (s) => navigate(`/moduly/diagnostika-metrik?agent=scrape-investigator&send=1&q=${encodeURIComponent(
    `Ze služby ${s.service} v namespace ${s.namespace} nechodí metriky. Proč?`)}`);
  const watched = useMemo(() => watchedData?.services || [], [watchedData]);
  const rows = useMemo(
    () => watched.map((w) => serviceRow(w, run?.result)).sort((a, b) => (ORDER[a.status] ?? 3) - (ORDER[b.status] ?? 3)),
    [watched, run],
  );
  const count = (st) => rows.filter((s) => st.includes(s.status)).length;
  const noVerify = count(["error"]);
  const failing = rows.filter((s) => s.status && s.status !== "pass");
  const context = {
    services: rows.slice(0, 30).map((s) => ({ service: `${s.namespace}/${s.service}`, status: s.status || "nezkontrolováno", problem: s.first_problem })),
  };
  const examples = failing.slice(0, 3).map((s) => `Proč ${s.service} nedává metriky?`);
  const watchedKeys = new Set(watched.map((w) => `${w.namespace}/${w.service}`));
  const scenariosMissing = SCENARIO_LIST.filter((k) => !watchedKeys.has(k));

  return (
    <>
      <PageHead
        title="Sběr metrik"
        info="Porovná sledované služby, ze kterých mají chodit metriky, se skutečným stavem v Prometheu. Kontroly jdou zleva doprava (Service → … → data), první červená je příčina. „Proč?“ pošle službu AI agentovi. Bez AI."
      >
        <AskButton onClick={() => chat.open()} />
        <button className={`btn ${editing ? "on" : ""}`} onClick={() => setEditing(!editing)}>
          <ListChecks /> Služby ({watched.length})
        </button>
        <RunPicker runs={runs} selectedId={selectedId} onSelect={setSelectedId} describe={runSummary} />
        <button className="btn btn-primary" onClick={start} disabled={busy || !watched.length}>
          {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Zkontrolovat"}
        </button>
      </PageHead>

      {status && status.scrape_check === false ? (
        <div className="banner warn"><AlertTriangle /><span className="grow">scrape-check není dostupný.</span></div>
      ) : null}
      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      {editing ? (
        <div className="card card-pad stack" style={{ gap: 10, marginBottom: 16 }}>
          <div className="chips">
            {watched.map((w) => (
              <span className="chip removable" key={`${w.namespace}/${w.service}`}>
                <span className="faint">{w.namespace}/</span>{w.service}
                <button className="chip-x" onClick={() => removeService(w)} title="Přestat sledovat"><X /></button>
              </span>
            ))}
            {!watched.length ? <span className="muted">Žádná sledovaná služba.</span> : null}
          </div>
          <div className="chips">
            <button className="chip" onClick={() => addServices(SCENARIO_LIST)} disabled={saving || !scenariosMissing.length}>
              <Plus size={14} /> Měřicí sada S00–S10
            </button>
          </div>
        </div>
      ) : null}

      {!watchedData ? (
        <div className="empty"><Loader2 className="spin" /></div>
      ) : !watched.length ? (
        <div className="card empty-hosts">
          <ScanSearch />
          <div className="muted">Zatím nesledujete žádnou službu</div>
          <AddService onAdd={addServices} busy={saving} />
        </div>
      ) : (
        <>
          <div className="toolbar" style={{ marginBottom: 16 }}>
            <div className="kpis" style={{ margin: 0 }}>
              <Kpi label="Sbírá se" value={count(["pass"])} />
              <Kpi label="Nesbírá se" value={count(["fail", "warn"])} tone="fail" />
              {noVerify ? <Kpi label="Nešlo ověřit" value={noVerify} tone="warn" /> : null}
            </div>
            <div style={{ flex: 1 }} />
            <AddService onAdd={addServices} busy={saving} />
          </div>

          <div className="card" style={{ overflow: "hidden" }}>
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
                  {rows.map((s) => {
                    const key = `${s.namespace}/${s.service}`;
                    return (
                      <ServiceRows key={key} s={s} open={!!open[key]} onAsk={ask}
                                   onToggle={() => setOpen((o) => ({ ...o, [key]: !o[key] }))} />
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      <AgentChat chat={chat} page="metriky" context={context} examples={examples.length ? examples : DEFAULT_EXAMPLES}
                 onChange={onChat} />
    </>
  );
}
