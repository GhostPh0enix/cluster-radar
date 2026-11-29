import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Activity, CheckCircle2, Eye, EyeOff, FlaskConical, Gauge, Info, Lightbulb, Play, ShieldCheck } from "lucide-react";

import { CHECKS, STATUS, rootCauseLabel } from "../format.js";
import { CERT_SCENARIOS, METRIC_SCENARIOS } from "../scenarios.js";
import MeasurePanel from "./MeasurePanel.jsx";

function MetricCard({ s, reveal, onAsk }) {
  return (
    <div className="card card-pad stack" style={{ gap: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <span className="pill brand mono">{s.id}</span>
        <h2 style={{ flex: 1 }}>{s.title}</h2>
        <span className={`pill ${s.set === "test" ? "violet" : ""}`} title={s.set === "test" ? "Sada pro měření (spec 31)" : "Sada pro ladění"}>
          {s.set}
        </span>
      </div>
      <div className="muted" style={{ fontSize: 12.5 }}>Namespace <code>{s.ns}</code></div>
      <div className="answer" style={{ whiteSpace: "normal", padding: "10px 12px" }}>„{s.question}“</div>
      {reveal ? (
        <>
          <div><span className="muted">Porucha: </span>{s.broken}</div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span className="muted">Správná odpověď:</span>
            <span className="pill pass"><CheckCircle2 /> {rootCauseLabel(s.rootCause)}</span>
            <code className="faint">{s.rootCause}</code>
          </div>
          <div className="muted" style={{ fontSize: 12.5 }}>Stopy: {s.signals}</div>
          <div className="reco"><Lightbulb /><div>{s.fix}</div></div>
        </>
      ) : (
        <div className="muted" style={{ fontSize: 12.5 }}>Řešení je skryté. Nejdřív se zeptejte agenta.</div>
      )}
      <div>
        <button className="btn" onClick={() => onAsk(s.question)}><Play /> Zeptat se agenta</button>
      </div>
    </div>
  );
}

function CertTable({ reveal }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="table">
        <thead>
          <tr>
            <th>Scénář</th>
            <th>Host a zdroj</th>
            {CHECKS.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
            <th>Výsledek</th>
          </tr>
        </thead>
        <tbody>
          {CERT_SCENARIOS.map((s) => (
            <tr key={s.id}>
              <td style={{ minWidth: 220 }}>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <span className="pill brand mono">{s.id}</span>
                  <b style={{ color: "var(--ink-strong)" }}>{s.title}</b>
                </div>
                <div className="muted" style={{ fontSize: 12.5, marginTop: 4 }}>{s.setup}</div>
              </td>
              <td>
                <div className="mono" style={{ color: "var(--ink-strong)", whiteSpace: "nowrap" }}>{s.host}</div>
                <div className="muted" style={{ fontSize: 12.5 }}>{s.source}</div>
              </td>
              {CHECKS.map((c) => (
                <td className="center" key={c.id}>
                  {reveal ? <span className={`pill ${s.expect[c.id]}`} style={{ height: 22 }}>{s.expect[c.id]}</span> : <span className="faint">?</span>}
                </td>
              ))}
              <td>{reveal ? <span className={`pill ${s.result}`}>{STATUS[s.result]}</span> : <span className="faint">?</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Scenarios() {
  const navigate = useNavigate();
  const [tab, setTab] = useState("metrics");
  const [reveal, setReveal] = useState(false);

  const ask = (q) => navigate(`/moduly/diagnostika-metrik?q=${encodeURIComponent(q)}`);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Testování</div>
          <h1>Testovací scénáře</h1>
          <p className="lead">Záměrně rozbité služby v clusteru se známou příčinou. Na co se zeptat a co je správná odpověď.</p>
        </div>
        <button className="btn" onClick={() => setReveal(!reveal)}>
          {reveal ? <EyeOff /> : <Eye />} {reveal ? "Skrýt řešení" : "Ukázat řešení"}
        </button>
      </div>

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16, gap: 12, flexWrap: "wrap" }}>
        <div className="segmented">
          <button className={tab === "metrics" ? "on" : ""} onClick={() => setTab("metrics")}>
            <Activity size={14} style={{ verticalAlign: -2 }} /> Sběr metrik ({METRIC_SCENARIOS.length})
          </button>
          <button className={tab === "certs" ? "on" : ""} onClick={() => setTab("certs")}>
            <ShieldCheck size={14} style={{ verticalAlign: -2 }} /> Certifikáty ({CERT_SCENARIOS.length})
          </button>
          <button className={tab === "measure" ? "on" : ""} onClick={() => setTab("measure")}>
            <Gauge size={14} style={{ verticalAlign: -2 }} /> Měření agenta
          </button>
        </div>
        {tab === "certs" ? (
          <button className="btn btn-primary" onClick={() => navigate("/moduly/certifikaty")}><Play /> Spustit kontrolu certifikátů</button>
        ) : null}
      </div>

      {tab === "measure" ? <MeasurePanel /> : tab === "metrics" ? (
        <>
          <div className="banner info">
            <Info />
            <span className="grow">
              Každý scénář je vlastní namespace s aplikací podinfo a jednou poruchou. Sada <b>test</b> slouží k měření
              (spec 31), agenta na ní neladíme.
            </span>
          </div>
          <div className="grid-3">
            {METRIC_SCENARIOS.map((s) => <MetricCard key={s.id} s={s} reveal={reveal} onAsk={ask} />)}
          </div>
        </>
      ) : (
        <div className="card" style={{ overflow: "hidden" }}>
          <div className="card-head">
            <h2><FlaskConical size={16} style={{ verticalAlign: -2 }} /> Namespace scn-cert</h2>
            <span className="sub">Self-signed certifikáty mimo cert-manager, hosty přes sslip.io na IP ingress LB</span>
          </div>
          <CertTable reveal={reveal} />
        </div>
      )}
    </>
  );
}
