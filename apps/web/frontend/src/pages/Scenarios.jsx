import { Fragment, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bot, ChevronDown, ChevronRight, Eye, EyeOff } from "lucide-react";

import { CHECKS, rootCauseLabel } from "../format.js";
import { CERT_SCENARIOS, METRIC_SCENARIOS } from "../scenarios.js";
import { PageHead, StatusIcon } from "../ui.jsx";

function MetricTable({ reveal, onAsk }) {
  const [open, setOpen] = useState({});
  return (
    <table className="table">
      <thead>
        <tr>
          <th>ID</th><th>Porucha</th><th>Sada</th>
          {reveal ? <th>Správná odpověď</th> : null}
          <th />
        </tr>
      </thead>
      <tbody>
        {METRIC_SCENARIOS.map((s) => (
          <Fragment key={s.id}>
            <tr className={reveal ? "clickable" : ""} onClick={() => reveal && setOpen((o) => ({ ...o, [s.id]: !o[s.id] }))}>
              <td className="mono">
                <div className="row-title">
                  {reveal ? (open[s.id] ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />) : null}
                  {s.id}
                </div>
              </td>
              <td><span className="host">{s.title}</span> <span className="faint mono">{s.ns}</span></td>
              <td><span className={`tag ${s.set}`} title={s.set === "test" ? "Jen pro měření, agenta na ní neladíme" : "Pro ladění agenta"}>{s.set}</span></td>
              {reveal ? <td>{rootCauseLabel(s.rootCause)}</td> : null}
              <td className="num" onClick={(e) => e.stopPropagation()}>
                <button className="btn btn-sm" onClick={() => onAsk(s.question)} title={s.question}><Bot /> Zeptat se</button>
              </td>
            </tr>
            {reveal && open[s.id] ? (
              <tr className="detail-row">
                <td colSpan={5}>
                  <div className="facts">
                    <span className="muted">Co je rozbité</span><span>{s.broken}</span>
                    <span className="muted">Stopy</span><span>{s.signals}</span>
                    <span className="muted">Oprava</span><span>{s.fix}</span>
                  </div>
                </td>
              </tr>
            ) : null}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}

function CertTable({ reveal }) {
  const [open, setOpen] = useState({});
  return (
    <table className="table">
      <thead>
        <tr>
          <th>ID</th><th>Porucha</th><th>Host</th>
          {reveal ? CHECKS.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>) : null}
          {reveal ? <th>Výsledek</th> : null}
        </tr>
      </thead>
      <tbody>
        {CERT_SCENARIOS.map((s) => (
          <Fragment key={s.id}>
            <tr className="clickable" onClick={() => setOpen((o) => ({ ...o, [s.id]: !o[s.id] }))}>
              <td className="mono">
                <div className="row-title">
                  {open[s.id] ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />}
                  {s.id}
                </div>
              </td>
              <td className="host">{s.title}</td>
              <td className="mono muted">{s.host.split(".")[0]}</td>
              {reveal ? CHECKS.map((c) => <td className="center" key={c.id}><StatusIcon status={s.expect[c.id]} title={c.label} /></td>) : null}
              {reveal ? <td><StatusIcon status={s.result} /></td> : null}
            </tr>
            {open[s.id] ? (
              <tr className="detail-row">
                <td colSpan={reveal ? CHECKS.length + 4 : 3}>
                  <div className="facts">
                    <span className="muted">Nastavení</span><span>{s.setup}</span>
                    <span className="muted">Host</span><span className="mono">{s.host}</span>
                    <span className="muted">Zdroj</span><span>{s.source}</span>
                  </div>
                </td>
              </tr>
            ) : null}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}

export default function Scenarios() {
  const navigate = useNavigate();
  const [tab, setTab] = useState("metrics");
  const [reveal, setReveal] = useState(false);
  const ask = (q) => navigate(`/moduly/diagnostika-metrik?q=${encodeURIComponent(q)}`);

  return (
    <>
      <PageHead
        title="Scénáře"
        info="Záměrně rozbité služby v clusteru se známou příčinou. Metriky: každý scénář je namespace scn-NN s aplikací podinfo a jednou poruchou. Sada test slouží jen k měření agenta (záložka Měření na stránce Agent). Certifikáty: hosty v namespace scn-cert, které najde kontrola certifikátů."
      >
        <div className="segmented">
          <button className={tab === "metrics" ? "on" : ""} onClick={() => setTab("metrics")}>Metriky ({METRIC_SCENARIOS.length})</button>
          <button className={tab === "certs" ? "on" : ""} onClick={() => setTab("certs")}>Certifikáty ({CERT_SCENARIOS.length})</button>
        </div>
        <button className={`btn ${reveal ? "on" : ""}`} onClick={() => setReveal(!reveal)}>
          {reveal ? <EyeOff /> : <Eye />} Řešení
        </button>
      </PageHead>

      <div className="card" style={{ overflow: "hidden" }}>
        <div style={{ overflowX: "auto" }}>
          {tab === "metrics" ? <MetricTable reveal={reveal} onAsk={ask} /> : <CertTable reveal={reveal} />}
        </div>
      </div>
    </>
  );
}
