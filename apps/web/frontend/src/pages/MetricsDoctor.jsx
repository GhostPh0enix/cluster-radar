import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, ChevronDown, ChevronRight, Lightbulb, Loader2, Lock, Plus, Send } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { CONFIDENCE, ago, fmtTime, rootCauseLabel } from "../format.js";
import { PageHead, StatusIcon } from "../ui.jsx";
import MeasurePanel from "./MeasurePanel.jsx";

const EXAMPLES = [
  { label: "scn-07", q: "Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?" },
  { label: "scn-10", q: "Ze služby podinfo v namespace scn-10 nechodí metriky. Proč?" },
  { label: "scn-04", q: "Prometheus nevidí target podinfo v namespace scn-04. Najdi příčinu." },
];
const CONF_STATUS = { high: "pass", medium: "warn", low: "fail" };

function Running({ inv }) {
  return (
    <div className="card card-pad running-card">
      <div className="scan" />
      <div>
        <h2>Agent vyšetřuje…</h2>
        <div className="muted" style={{ marginTop: 4 }}>{inv.question}</div>
      </div>
    </div>
  );
}

function Result({ inv }) {
  const [more, setMore] = useState(false);
  if (inv.status === "error") {
    return <div className="banner warn"><AlertTriangle /><span className="grow">{inv.error}</span></div>;
  }
  const d = inv.diagnosis;
  return (
    <div className="card">
      <div className="card-body stack" style={{ paddingTop: 18 }}>
        <div>
          <div className="muted">{inv.question}</div>
          <div className="root-cause">{rootCauseLabel(d?.root_cause || "unknown")}</div>
          <div className="chips" style={{ marginTop: 8 }}>
            {d?.confidence ? <span className={`pill ${d.confidence}`}>{CONFIDENCE[d.confidence]}</span> : null}
            <span className="pill">{inv.tool_calls ?? "?"} kroků · {inv.duration_s ?? "?"} s</span>
          </div>
        </div>

        {d?.summary ? <div className="summary">{d.summary}</div> : null}
        {d?.recommendation ? <div className="reco"><Lightbulb /><div>{d.recommendation}</div></div> : null}

        {d?.steps?.length ? (
          <ol className="timeline">
            {d.steps.map((s, i) => (
              <li key={i}>
                <span className="n">{s.n || i + 1}</span>
                <div><code className="tool">{s.tool}</code> {s.observation}</div>
              </li>
            ))}
          </ol>
        ) : null}

        <div>
          <button className="btn btn-ghost btn-sm" onClick={() => setMore(!more)}>
            {more ? <ChevronDown /> : <ChevronRight />} Důkazy a celá odpověď
          </button>
          {more ? (
            <div className="stack" style={{ gap: 8, marginTop: 8 }}>
              {(d?.evidence || []).map((e, i) => (
                <div key={i} className="mono muted">[{e.source}] {e.query} → {e.result}</div>
              ))}
              {inv.answer ? <div className="answer mono">{inv.answer}</div> : null}
              <div className="faint">{inv.model || "model ?"} · {fmtTime(inv.finished_at)}</div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Ask() {
  const [params, setParams] = useSearchParams();
  const { data: history, reload } = useApi("/investigations", 0);
  const [question, setQuestion] = useState(() => params.get("q") || "");
  const [current, setCurrent] = useState(null);
  const [error, setError] = useState(null);
  const selectedId = params.get("id");

  // Bez výběru ukaž poslední vyšetřování (pokud uživatel nepřišel s otázkou).
  useEffect(() => {
    if (!selectedId && !params.get("q") && !params.get("new") && history?.length) {
      setParams({ id: history[0].id }, { replace: true });
    }
  }, [history, selectedId, params, setParams]);

  useEffect(() => {
    if (!selectedId) { setCurrent(null); return undefined; }
    let alive = true;
    pollUntilDone(`/investigations/${selectedId}`, (inv) => alive && setCurrent(inv))
      .then(() => alive && reload())
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [selectedId, reload]);

  async function submit(e) {
    e?.preventDefault();
    if (question.trim().length < 5) return;
    setError(null);
    try {
      const { id } = await api("/investigations", { method: "POST", body: { question } });
      setQuestion("");
      setParams({ id });
      reload();
    } catch (err) {
      setError(err.message);
    }
  }

  const busy = current?.status === "running";

  return (
    <div className="split">
      <aside className="card history">
        <button className="list-item clickable new-q" onClick={() => { setQuestion(""); setParams({ new: 1 }); }}>
          <Plus size={16} /> Nový dotaz
        </button>
        <ul className="list">
          {(history || []).map((h) => (
            <li
              key={h.id}
              className={`list-item clickable ${String(h.id) === selectedId ? "selected" : ""}`}
              onClick={() => setParams({ id: h.id })}
            >
              <StatusIcon
                status={h.status === "running" ? "running" : h.status === "error" ? "error" : CONF_STATUS[h.diagnosis?.confidence] || "skip"}
                title={h.diagnosis ? CONFIDENCE[h.diagnosis.confidence] : undefined}
              />
              <div className="grow">
                <div className="title">{h.status === "done" ? rootCauseLabel(h.diagnosis?.root_cause) : h.question}</div>
                <div className="meta">{h.question.match(/scn-[\w-]+/)?.[0] || ""} · {ago(h.created_at)}</div>
              </div>
            </li>
          ))}
          {history && !history.length ? <li className="empty">Zatím žádné dotazy.</li> : null}
        </ul>
      </aside>

      <div className="stack">
        {error ? <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{error}</span></div> : null}
        <form className="ask" onSubmit={submit}>
          <textarea
            className="textarea"
            rows={2}
            placeholder="Ze služby X v namespace Y nechodí metriky. Proč?"
            aria-label="Dotaz pro agenta"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(); }}
          />
          <button className="btn btn-primary" type="submit" disabled={busy || question.trim().length < 5} title="Ctrl + Enter">
            {busy ? <Loader2 className="spin" /> : <Send />} Vyšetřit
          </button>
        </form>
        {!question ? (
          <div className="chips">
            <span className="faint">Zkusit:</span>
            {EXAMPLES.map((ex) => (
              <button type="button" className="chip" key={ex.label} onClick={() => setQuestion(ex.q)}>{ex.label}</button>
            ))}
          </div>
        ) : null}

        {current ? (current.status === "running" ? <Running inv={current} /> : <Result inv={current} />) : null}
      </div>
    </div>
  );
}

export default function MetricsDoctor() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "mereni" ? "measure" : "ask";

  return (
    <>
      <PageHead
        title="Agent"
        info="AI agent (Kagent) dostane popis problému se sběrem metrik, sám projde ServiceMonitory, targety v Prometheu, síťové toky v Hubble a politiky a vrátí příčinu s důkazy. Má jen práva ke čtení. Měření pošle agentovi otázky z testovacích scénářů a porovná odpovědi se správnou příčinou."
      >
        <span className="pill" title="Agent v clusteru nic nemění"><Lock /> jen čtení</span>
        <div className="segmented">
          <button className={tab === "ask" ? "on" : ""} onClick={() => setParams({})}>Dotaz</button>
          <button className={tab === "measure" ? "on" : ""} onClick={() => setParams({ tab: "mereni" })}>Měření</button>
        </div>
      </PageHead>
      {tab === "measure" ? <MeasurePanel /> : <Ask />}
    </>
  );
}
