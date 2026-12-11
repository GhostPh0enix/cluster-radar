import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Download, Loader2, Play, Square, XCircle } from "lucide-react";

import { api, useApi } from "../api.js";
import { CONFIDENCE, rootCauseLabel } from "../format.js";
import { Kpi, RunPicker } from "../ui.jsx";

const SET_LABEL = { dev: "Sada dev", test: "Sada test", all: "Všechny", custom: "Výběr" };

function Summary({ m }) {
  const s = m.summary || {};
  return (
    <div className="kpis">
      <Kpi label="Správně" value={`${s.correct ?? 0} / ${s.evaluated ?? 0}`} />
      <Kpi label="Falešné nálezy" value={s.false_findings ?? 0} tone="fail" />
      <Kpi label="Průměrný čas" value={s.avg_duration_s != null ? `${s.avg_duration_s} s` : "–"} />
      <Kpi label="Cena" value={s.total_cost_usd != null ? `${s.total_cost_usd.toFixed(2)} $` : "–"} />
    </div>
  );
}

function Rows({ m }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="table">
        <thead>
          <tr>
            <th>Scénář</th><th>Běh</th><th>Očekáváno</th><th>Agent</th>
            <th>Jistota</th><th className="num">Čas</th><th className="num">Kroky</th><th className="num">Cena</th>
          </tr>
        </thead>
        <tbody>
          {m.rows.map((r) => (
            <tr key={r.seq}>
              <td><span className="mono">{r.scenario}</span></td>
              <td>{r.run}</td>
              <td className="muted">{rootCauseLabel(r.expected)}</td>
              <td>
                <Link className="link" to={`/moduly/diagnostika-metrik?id=${r.investigation_id}`} style={{ fontWeight: 500 }}>
                  {r.correct ? <CheckCircle2 color="var(--ok)" /> : <XCircle color="var(--fail)" />}
                  {r.error ? "Chyba běhu" : rootCauseLabel(r.root_cause)}
                </Link>
              </td>
              <td>{r.confidence ? <span className={`pill ${r.confidence}`}>{CONFIDENCE[r.confidence]}</span> : "–"}</td>
              <td className="num">{r.duration_s != null ? `${r.duration_s} s` : "–"}</td>
              <td className="num">{r.tool_calls ?? "–"}</td>
              <td className="num">{r.cost_usd != null ? `${r.cost_usd.toFixed(3)} $` : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function MeasurePanel() {
  const { data: cfg, reload: reloadCfg } = useApi("/measurements/config");
  const { data: history, reload: reloadHistory } = useApi("/measurements");
  const [set, setSet] = useState("dev");
  const [runs, setRuns] = useState(1);
  const [selectedId, setSelectedId] = useState(null);
  const [m, setM] = useState(null);
  const [error, setError] = useState(null);

  // Výchozí výběr: běžící, jinak poslední měření.
  useEffect(() => {
    if (!selectedId && history?.length) setSelectedId(history[0].id);
  }, [history, selectedId]);

  useEffect(() => {
    if (!selectedId) return undefined;
    let alive = true;
    let timer;
    const load = async () => {
      try {
        const data = await api(`/measurements/${selectedId}`);
        if (!alive) return;
        setM(data);
        if (data.status === "running" || data.status === "cancelling") timer = setTimeout(load, 3000);
        else { reloadHistory(); reloadCfg(); }
      } catch (e) { if (alive) setError(e.message); }
    };
    load();
    return () => { alive = false; clearTimeout(timer); };
  }, [selectedId, reloadHistory, reloadCfg]);

  const count = cfg?.sets?.[set]?.length || 0;
  const total = count * runs;
  const estimate = cfg?.est_run_usd != null ? (total * cfg.est_run_usd).toFixed(2) : "?";
  const busy = !!cfg?.running || m?.status === "running" || m?.status === "cancelling";

  async function start() {
    const ok = window.confirm(
      `Spustí ${total} běhů agenta (model ${cfg?.model}). Odhad ceny ~${estimate} USD z API klíče projektu. Pokračovat?`,
    );
    if (!ok) return;
    setError(null);
    try {
      const res = await api("/measurements", { method: "POST", body: { scenario_set: set, runs } });
      setSelectedId(res.id);
      reloadCfg();
      reloadHistory();
    } catch (e) { setError(e.message); }
  }

  async function cancel() {
    await api(`/measurements/${m.id}/cancel`, { method: "POST" }).catch((e) => setError(e.message));
  }

  return (
    <div className="stack">
      <div className="card card-pad toolbar">
        <div className="segmented" title="Sada scénářů (test slouží jen k měření)">
          {["dev", "test", "all"].map((s) => (
            <button key={s} className={set === s ? "on" : ""} onClick={() => setSet(s)}>
              {SET_LABEL[s]} ({cfg?.sets?.[s]?.length ?? "…"})
            </button>
          ))}
        </div>
        <div className="segmented" title="Běhů na scénář">
          {[1, 2, 3].map((n) => (
            <button key={n} className={runs === n ? "on" : ""} onClick={() => setRuns(n)}>{n}×</button>
          ))}
        </div>
        <span className="muted">~{estimate} USD · ~{Math.round((total * 30) / 60)} min · {cfg?.model || "…"}</span>
        <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
          {busy && m ? <button className="btn" onClick={cancel} disabled={m.status === "cancelling"}><Square /> Zrušit</button> : null}
          <button className="btn btn-primary" onClick={start} disabled={busy || !cfg}>
            {busy ? <Loader2 className="spin" /> : <Play />} Spustit měření
          </button>
        </div>
      </div>
      {error ? <div className="banner warn" style={{ margin: 0 }}><XCircle /><span className="grow">{error}</span></div> : null}

      {m ? (
        <>
          <div className="toolbar">
            <RunPicker
              runs={history} selectedId={selectedId} onSelect={setSelectedId}
              describe={(h) => `${SET_LABEL[h.scenario_set]} ${h.runs}× · ${h.model} · ${h.summary.correct}/${h.summary.evaluated}`}
            />
            {m.status !== "done" ? (
              <span className={`pill ${m.status === "error" ? "error" : "running"}`}>
                {m.status === "running" ? <Loader2 className="spin" /> : null}
                {{ running: "Běží", cancelling: "Ruší se", cancelled: "Zrušeno", error: "Chyba" }[m.status]} {m.done}/{m.total}
              </span>
            ) : null}
            <a className="btn btn-sm" style={{ marginLeft: "auto" }} href={`${window.location.origin}/api/measurements/${m.id}/csv`}>
              <Download /> CSV
            </a>
          </div>
          {m.status === "running" ? (
            <div className="progress"><div style={{ width: `${(100 * m.done) / m.total}%` }} /></div>
          ) : null}
          <Summary m={m} />
          <div className="card" style={{ overflow: "hidden" }}>{m.rows.length ? <Rows m={m} /> : <div className="empty">Čekám na první výsledek…</div>}</div>
        </>
      ) : null}
    </div>
  );
}
