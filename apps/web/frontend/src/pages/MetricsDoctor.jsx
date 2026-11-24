import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, Bot, ChevronDown, ChevronRight, Lightbulb, Loader2, Search, Send } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { CONFIDENCE, ago, fmtTime, rootCauseLabel } from "../format.js";

const EXAMPLES = [
  "Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?",
  "Ze služby podinfo v namespace scn-10 nechodí metriky. Proč?",
  "Prometheus nevidí target podinfo v namespace scn-04. Najdi příčinu.",
];

function Running({ inv }) {
  return (
    <div className="card card-pad" style={{ display: "flex", gap: 18, alignItems: "center" }}>
      <div className="scan" />
      <div>
        <h2>Agent vyšetřuje…</h2>
        <div className="muted" style={{ marginTop: 4 }}>„{inv.question}“</div>
        <div className="muted" style={{ fontSize: 12.5, marginTop: 6 }}>
          Prochází ServiceMonitory, targety v Prometheu, síťové toky v Hubble a politiky. Obvykle 15–40 s.
        </div>
      </div>
    </div>
  );
}

function Result({ inv }) {
  const [raw, setRaw] = useState(false);
  if (inv.status === "error") {
    return (
      <div className="card card-pad">
        <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{inv.error}</span></div>
      </div>
    );
  }
  const d = inv.diagnosis;
  return (
    <div className="card">
      <div className="card-head" style={{ alignItems: "flex-start" }}>
        <div>
          <div className="eyebrow">Diagnóza</div>
          <div className="root-cause" style={{ marginTop: 4 }}>{rootCauseLabel(d?.root_cause || "unknown")}</div>
          <div className="muted" style={{ marginTop: 4 }}>„{inv.question}“</div>
        </div>
        <div className="chips" style={{ justifyContent: "flex-end" }}>
          {d?.confidence ? <span className={`pill ${d.confidence}`}>{CONFIDENCE[d.confidence]}</span> : null}
          {d?.service ? <span className="pill">{d.service.namespace}/{d.service.name}</span> : null}
        </div>
      </div>
      <div className="card-body stack">
        {d?.summary ? <div style={{ fontSize: 15, color: "var(--ink-strong)" }}>{d.summary}</div> : null}
        {d?.recommendation ? (
          <div className="reco"><Lightbulb /><div><b>Doporučení:</b> {d.recommendation}</div></div>
        ) : null}

        {d?.steps?.length ? (
          <div>
            <h2 style={{ fontSize: 14, marginBottom: 8 }}>Postup agenta</h2>
            <ol className="timeline">
              {d.steps.map((s, i) => (
                <li key={i}>
                  <span className="n">{s.n || i + 1}</span>
                  <div>
                    <code className="pill brand" style={{ height: 22 }}>{s.tool}</code>
                    {s.observation ? <div style={{ marginTop: 4 }}>{s.observation}</div> : null}
                  </div>
                </li>
              ))}
            </ol>
          </div>
        ) : null}

        {d?.evidence?.length ? (
          <div>
            <h2 style={{ fontSize: 14, marginBottom: 8 }}>Důkazy</h2>
            {d.evidence.map((e, i) => (
              <div key={i} className="mono muted" style={{ padding: "3px 0" }}>[{e.source}] {e.query} → {e.result}</div>
            ))}
          </div>
        ) : null}

        <div className="muted" style={{ fontSize: 12.5 }}>
          {inv.model || "model ?"} · {inv.tool_calls ?? "?"} volání nástrojů · {inv.duration_s ?? "?"} s · {fmtTime(inv.finished_at)}
        </div>
        {inv.answer ? (
          <div>
            <button className="btn btn-ghost" style={{ padding: 0, height: 28 }} onClick={() => setRaw(!raw)}>
              {raw ? <ChevronDown /> : <ChevronRight />} Celá odpověď agenta
            </button>
            {raw ? <div className="answer mono">{inv.answer}</div> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default function MetricsDoctor() {
  const [params, setParams] = useSearchParams();
  const { data: history, reload } = useApi("/investigations", 0);
  const [question, setQuestion] = useState(() => params.get("q") || "");
  const [current, setCurrent] = useState(null);
  const [error, setError] = useState(null);
  const selectedId = params.get("id");

  useEffect(() => {
    if (!selectedId) { setCurrent(null); return; }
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
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Modul 2 · AI agent</div>
          <h1>Diagnostika metrik</h1>
          <p className="lead">Popište, ze které služby nechodí metriky. Agent projde cluster krok po kroku a najde příčinu. V clusteru nic nemění.</p>
        </div>
      </div>

      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="grid-2">
        <div className="stack">
          <form className="card card-pad stack" style={{ gap: 12 }} onSubmit={submit}>
            <div className="field">
              <label htmlFor="q">Dotaz pro agenta</label>
              <textarea
                id="q"
                className="textarea"
                placeholder="Ze služby X v namespace Y nechodí metriky. Proč?"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(); }}
              />
            </div>
            <div className="chips">
              {EXAMPLES.map((ex) => (
                <button type="button" className="chip" key={ex} onClick={() => setQuestion(ex)}>{ex.split(".")[0]}</button>
              ))}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="muted" style={{ fontSize: 12.5 }}>Ctrl + Enter odešle</span>
              <button className="btn btn-primary" type="submit" disabled={busy || question.trim().length < 5}>
                {busy ? <Loader2 className="spin" /> : <Send />} Vyšetřit
              </button>
            </div>
          </form>

          {current ? (current.status === "running" ? <Running inv={current} /> : <Result inv={current} />) : (
            <div className="card empty">
              <Bot />
              <div>Zeptejte se agenta nebo vyberte vyšetřování z historie.</div>
            </div>
          )}
        </div>

        <div className="card" style={{ alignSelf: "start" }}>
          <div className="card-head"><h2>Historie dotazů</h2><Search size={16} className="muted" /></div>
          <ul className="list">
            {(history || []).map((h) => (
              <li
                key={h.id}
                className={`list-item clickable ${h.id === selectedId ? "selected" : ""}`}
                onClick={() => setParams({ id: h.id })}
              >
                <div className="grow">
                  <div className="title" style={{ fontSize: 13 }}>{h.question}</div>
                  <div className="meta">{ago(h.created_at)}</div>
                </div>
                {h.status === "running" ? <span className="pill running"><Loader2 className="spin" /></span>
                  : h.status === "error" ? <span className="pill error">Chyba</span>
                    : <span className={`pill ${h.diagnosis?.confidence || ""}`} title={rootCauseLabel(h.diagnosis?.root_cause)}>
                        {h.diagnosis?.root_cause || "unknown"}
                      </span>}
              </li>
            ))}
            {history && !history.length ? <li className="empty">Zatím žádné dotazy.</li> : null}
          </ul>
        </div>
      </div>
    </>
  );
}
