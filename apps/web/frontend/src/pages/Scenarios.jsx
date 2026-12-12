import { Fragment, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bot, ChevronDown, ChevronRight, Eye, EyeOff, MessageCircle } from "lucide-react";

import { AgentChat, useAgentChat } from "../chat.jsx";
import { CHECKS, rootCauseLabel } from "../format.js";
import { CERT_SCENARIOS, DEMO_HOSTS, DEMO_SERVICES, METRIC_SCENARIOS } from "../scenarios.js";
import { PageHead, StatusIcon } from "../ui.jsx";

// Demo prostředí (spec 32): služba / host, co je rozbité, správná odpověď agenta. „Zeptat se“ otevře chat s radarem.
function DemoTable({ items, kind, reveal, onAsk }) {
  return (
    <table className="table">
      <thead>
        <tr>
          <th>{kind === "svc" ? "Služba" : "Host"}</th>
          <th>{kind === "svc" ? "Co dělá" : "Zdroj"}</th>
          {reveal ? <th>Porucha</th> : null}
          {reveal ? <th>Správná odpověď</th> : null}
          <th className="center" title="Vzor v měřicí sadě">Vzor</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {items.map((s) => (
          <tr key={s.id}>
            <td className="nowrap">
              {kind === "svc"
                ? <><span className="faint">{s.id.split("/")[0]}/</span><span className="host">{s.id.split("/")[1]}</span></>
                : <div className="row-title">{reveal ? <StatusIcon status={s.result} /> : null}<span className="host">{s.id}</span></div>}
            </td>
            <td className="muted">{kind === "svc" ? s.what : s.source}</td>
            {reveal ? <td>{s.broken}</td> : null}
            {reveal ? <td>{rootCauseLabel(s.rootCause)}</td> : null}
            <td className="center mono faint">{s.pattern}</td>
            <td className="num">
              <button className="btn btn-sm" onClick={() => onAsk(s)} title={s.question}><MessageCircle /> Zeptat se</button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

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

function Section({ title, count, children }) {
  return (
    <>
      <div className="section-title"><h2>{title}</h2><span className="count">{count}</span></div>
      <div className="card" style={{ overflow: "hidden", marginBottom: 8 }}>
        <div style={{ overflowX: "auto" }}>{children}</div>
      </div>
    </>
  );
}

export default function Scenarios() {
  const navigate = useNavigate();
  const [tab, setTab] = useState("demo");
  const [reveal, setReveal] = useState(false);
  const chat = useAgentChat();
  // Měřicí sada se ptá měřeného agenta (scrape-investigator), dotaz se jen předvyplní.
  const ask = (q) => navigate(`/moduly/diagnostika-metrik?agent=scrape-investigator&q=${encodeURIComponent(q)}`);
  const askDemo = (s, page) => chat.open(s.question, { page, context: { selected: page === "metriky" ? { service: s.id } : { host: s.id } } });

  return (
    <>
      <PageHead
        title="Scénáře"
        info="Záměrně rozbité služby a domény se známou příčinou. Demo prostředí je e-shop Pražírna (služby v namespace shop, checkout, payments…, domény *.gphoenix.eu) pro předvedení. Měřicí sada (scn-NN, scn-cert) má stejné poruchy a slouží k měření agenta; sadu test agentovi při ladění neukazujeme."
      >
        <div className="segmented">
          <button className={tab === "demo" ? "on" : ""} onClick={() => setTab("demo")}>Demo prostředí</button>
          <button className={tab === "measure" ? "on" : ""} onClick={() => setTab("measure")}>Měřicí sada</button>
        </div>
        <button className={`btn ${reveal ? "on" : ""}`} onClick={() => setReveal(!reveal)}>
          {reveal ? <EyeOff /> : <Eye />} Řešení
        </button>
      </PageHead>

      {tab === "demo" ? (
        <>
          <Section title="Služby" count={DEMO_SERVICES.length}>
            <DemoTable items={DEMO_SERVICES} kind="svc" reveal={reveal} onAsk={(s) => askDemo(s, "metriky")} />
          </Section>
          <Section title="Domény" count={DEMO_HOSTS.length}>
            <DemoTable items={DEMO_HOSTS} kind="host" reveal={reveal} onAsk={(s) => askDemo(s, "certifikaty")} />
          </Section>
        </>
      ) : (
        <>
          <Section title="Metriky" count={METRIC_SCENARIOS.length}><MetricTable reveal={reveal} onAsk={ask} /></Section>
          <Section title="Certifikáty" count={CERT_SCENARIOS.length}><CertTable reveal={reveal} /></Section>
        </>
      )}

      <AgentChat chat={chat} page="agent" examples={DEMO_SERVICES.slice(7, 9).map((s) => s.question)} />
    </>
  );
}
