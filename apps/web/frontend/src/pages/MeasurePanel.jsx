import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Download, Gauge, Loader2, Play, Square, XCircle } from "lucide-react";

import { api, useApi } from "../api.js";
import { CONFIDENCE, fmtTime, rootCauseLabel } from "../format.js";

const SET_LABEL = { dev: "Sada dev", test: "Sada test", all: "Všechny", custom: "Výběr" };

function Summary({ m }) {
  const s = m.summary || {};
  const tiles = [
    { label: "Správně", value: `${s.correct ?? 0} / ${s.evaluated ?? 0}`, cls: "" },
    { label: "Falešné nálezy", value: s.false_findings ?? 0, cls: s.false_findings ? "fail" : "" },
    { label: "Průměrný čas", value: s.avg_duration_s != null ? `${s.avg_duration_s} s` : "–", cls: "info" },
    { label: "Cena celkem", value: s.total_cost_usd != null ? `${s.total_cost_usd.toFixed(2)} USD` : "–", cls: "violet" },
  ];
  return (
    <div className="grid-4">
      {tiles.map((t) => (
        <div className="card card-pad" key={t.label}>
          <div className="muted" style={{ fontWeight: 600 }}>{t.label}</div>
          <div className="big" style={{ marginTop: 6, fontSize: 24 }}>{t.value}</div>
        </div>
      ))}
    </div>
  );
}

function Rows({ m }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="table">
        <thead>
          <tr>
            <th>Scénář</th><th>Běh</th><th>Očekávaná příčina</th><th>Odpověď agenta</th>
            <th>Jistota</th><th>Čas</th><th>Nástroje</th><th>Cena</th>
          </tr>
        </thead>
        <tbody>
          {m.rows.map((r) => (
            <tr key={r.seq}>
              <td><span className="pill brand mono">{r.scenario}</span></td>
              <td>{r.run}</td>
              <td className="muted">{rootCauseLabel(r.expected)}</td>
              <td>
                <Link className="link" to={`/moduly/diagnostika-metrik?id=${r.investigation_id}`} style={{ fontWeight: 500 }}>
                  {r.correct ? <CheckCircle2 color="var(--ok)" /> : <XCircle color="var(--fail)" />}
                  {r.error ? "Chyba běhu" : rootCauseLabel(r.root_cause)}
                </Link>
              </td>
              <td>{r.confidence ? <span className={`pill ${r.confidence}`}>{CONFIDENCE[r.confidence]}</span> : "–"}</td>
              <td style={{ whiteSpace: "nowrap" }}>{r.duration_s != null ? `${r.duration_s} s` : "–"}</td>
              <td>{r.tool_calls ?? "–"}</td>
              <td style={{ whiteSpace: "nowrap" }}>{r.cost_usd != null ? `${r.cost_usd.toFixed(3)} $` : "–"}</td>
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
      <div className="card card-pad stack" style={{ gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2><Gauge size={16} style={{ verticalAlign: -2 }} /> Měření agenta (spec 31)</h2>
            <div className="muted" style={{ marginTop: 4 }}>
              Pošle agentovi otázky ze scénářů a porovná odpověď se správnou příčinou. Stejné jako <code>scenarios/measure.py</code>,
              ale bez přístupu do clusteru.
            </div>
          </div>
          <span className="pill violet">Model: {cfg?.model || "…"}</span>
        </div>
        <div style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
          <div className="field">
            <label>Sada</label>
            <div className="segmented">
              {["dev", "test", "all"].map((s) => (
                <button key={s} className={set === s ? "on" : ""} onClick={() => setSet(s)}>
                  {SET_LABEL[s]} ({cfg?.sets?.[s]?.length ?? "…"})
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label>Běhů na scénář</label>
            <div className="segmented">
              {[1, 2, 3].map((n) => (
                <button key={n} className={runs === n ? "on" : ""} onClick={() => setRuns(n)}>{n}×</button>
              ))}
            </div>
          </div>
          <div className="muted" style={{ fontSize: 12.5, paddingBottom: 8 }}>
            {total} běhů · odhad ~{estimate} USD · ~{Math.round((total * 30) / 60)} min
          </div>
          <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
            {busy && m ? <button className="btn" onClick={cancel} disabled={m.status === "cancelling"}><Square /> Zrušit</button> : null}
            <button className="btn btn-primary" onClick={start} disabled={busy || !cfg}>
              {busy ? <Loader2 className="spin" /> : <Play />} Spustit měření
            </button>
          </div>
        </div>
        <div className="muted" style={{ fontSize: 12.5 }}>
          Model se přepíná v Gitu (<code>agent/agent.yaml</code>, <code>declarative.modelConfig</code>). Sada <b>test</b> je jen na měření,
          agenta na ní neladíme. Měření jde z API klíče projektu (rozpočet 100 USD).
        </div>
        {error ? <div className="banner warn" style={{ margin: 0 }}><XCircle /><span className="grow">{error}</span></div> : null}
      </div>

      {m ? (
        <>
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <h2>{SET_LABEL[m.scenario_set]} · {m.runs}× · {m.model}</h2>
            <span className={`pill ${m.status === "done" ? "done" : m.status === "error" ? "error" : "running"}`}>
              {m.status === "running" ? <Loader2 className="spin" /> : null}
              {{ running: "Běží", cancelling: "Ruší se", done: "Hotovo", cancelled: "Zrušeno", error: "Chyba" }[m.status]}
              {" "}{m.done}/{m.total}
            </span>
            <span className="muted" style={{ fontSize: 12.5 }}>{fmtTime(m.created_at)}</span>
            <a className="btn" style={{ marginLeft: "auto" }} href={`${window.location.origin}/api/measurements/${m.id}/csv`}>
              <Download /> CSV
            </a>
          </div>
          {m.status === "running" ? (
            <div style={{ height: 6, borderRadius: 99, background: "var(--surface-muted)", overflow: "hidden" }}>
              <div style={{ width: `${(100 * m.done) / m.total}%`, height: "100%", background: "var(--brand-400)", transition: "width .4s" }} />
            </div>
          ) : null}
          <Summary m={m} />
          <div className="card" style={{ overflow: "hidden" }}>{m.rows.length ? <Rows m={m} /> : <div className="empty">Čekám na první výsledek…</div>}</div>
        </>
      ) : null}

      {history?.length ? (
        <div className="card">
          <div className="card-head"><h2>Historie měření</h2></div>
          <ul className="list">
            {history.map((h) => (
              <li key={h.id} className={`list-item clickable ${h.id === selectedId ? "selected" : ""}`} onClick={() => setSelectedId(h.id)}>
                <div className="grow">
                  <div className="title" style={{ fontSize: 13 }}>{SET_LABEL[h.scenario_set]} · {h.runs}× · {h.model}</div>
                  <div className="meta">{fmtTime(h.created_at)}</div>
                </div>
                <span className="pill">{h.summary.correct}/{h.summary.evaluated} správně</span>
                {h.summary.total_cost_usd != null ? <span className="pill violet">{h.summary.total_cost_usd.toFixed(2)} USD</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
