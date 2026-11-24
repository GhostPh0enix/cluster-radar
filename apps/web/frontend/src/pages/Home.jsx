import { Link } from "react-router-dom";
import {
  Activity, AlertTriangle, ArrowRight, CheckCircle2, Clock, Cpu, Inbox, Loader2, ShieldCheck, XCircle,
} from "lucide-react";

import { useApi } from "../api.js";
import { CONFIDENCE, ago, fmtTime, rootCauseLabel } from "../format.js";

function CertCard({ cc }) {
  const last = cc?.last_run;
  const allOk = last && cc.targets_fail === 0 && cc.targets_warn === 0;
  return (
    <div className="card card-pad stack" style={{ gap: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <div className="eyebrow">Certifikáty</div>
          <h2 style={{ marginTop: 4 }}>Poslední kontrola</h2>
        </div>
        <div className={`kpi-icon ${cc?.targets_fail ? "fail" : cc?.targets_warn ? "warn" : ""}`}><ShieldCheck /></div>
      </div>
      {last ? (
        <>
          <div className="big">
            {cc.targets_ok}<small>/ {cc.targets_total} hostů v pořádku</small>
          </div>
          <div className="chips">
            {allOk ? <span className="pill pass"><CheckCircle2 /> Vše v pořádku</span> : null}
            {cc.targets_warn ? <span className="pill warn"><AlertTriangle /> {cc.targets_warn} varování</span> : null}
            {cc.targets_fail ? <span className="pill fail"><XCircle /> {cc.targets_fail} chyba</span> : null}
          </div>
          <div className="muted" style={{ fontSize: 12.5 }}>
            <Clock size={13} style={{ verticalAlign: -2 }} /> {fmtTime(last.started_at)} · {cc.runs_week} kontrol za 7 dní
          </div>
        </>
      ) : (
        <div className="muted">Zatím neproběhla žádná kontrola.</div>
      )}
      <Link to="/moduly/certifikaty" className="link">Otevřít certifikáty <ArrowRight /></Link>
    </div>
  );
}

function AgentCard({ inv }) {
  const last = inv?.last;
  const d = last?.diagnosis;
  return (
    <div className="card card-pad stack" style={{ gap: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <div className="eyebrow">Diagnostika metrik</div>
          <h2 style={{ marginTop: 4 }}>Poslední vyšetřování</h2>
        </div>
        <div className="kpi-icon violet"><Activity /></div>
      </div>
      {last ? (
        <>
          <div style={{ fontSize: 18, fontWeight: 700, color: "var(--ink-strong)" }}>{rootCauseLabel(d?.root_cause)}</div>
          <div className="muted" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>„{last.question}“</div>
          <div className="chips">
            {d?.confidence ? <span className={`pill ${d.confidence}`}>{CONFIDENCE[d.confidence]}</span> : null}
            <span className="pill">{inv.total_week} dotazů za 7 dní</span>
          </div>
        </>
      ) : (
        <div className="muted">Agentovi zatím nikdo nepoložil otázku.</div>
      )}
      <Link to="/moduly/diagnostika-metrik" className="link">Zeptat se agenta <ArrowRight /></Link>
    </div>
  );
}

function StatusCard({ status, model }) {
  const rows = [
    { label: "Kontrola certifikátů", ok: status?.cert_check, hint: "cert-check" },
    { label: "AI agent", ok: status?.agent, hint: "Kagent · scrape-investigator" },
  ];
  return (
    <div className="card card-pad stack" style={{ gap: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <div className="eyebrow">Systém</div>
          <h2 style={{ marginTop: 4 }}>Stav modulů</h2>
        </div>
        <div className="kpi-icon info"><Cpu /></div>
      </div>
      <div>
        {rows.map((r) => (
          <div className="status-row" key={r.label}>
            <span className={`dot ${status ? (r.ok ? "ok" : "fail") : ""}`} />
            <div className="grow">
              <div style={{ fontWeight: 600, color: "var(--ink-strong)" }}>{r.label}</div>
              <div className="muted" style={{ fontSize: 12.5 }}>{r.hint}</div>
            </div>
            <span className={`pill ${status ? (r.ok ? "ok" : "fail") : ""}`}>{status ? (r.ok ? "Dostupný" : "Nedostupný") : "…"}</span>
          </div>
        ))}
        <div className="status-row">
          <span className="dot ok" />
          <div className="grow">
            <div style={{ fontWeight: 600, color: "var(--ink-strong)" }}>Model agenta</div>
            <div className="muted" style={{ fontSize: 12.5 }}>Anthropic</div>
          </div>
          <span className="pill brand">{model || "…"}</span>
        </div>
      </div>
    </div>
  );
}

function ActivityList({ items }) {
  if (!items) return <div className="empty"><Loader2 className="spin" /></div>;
  if (!items.length) return <div className="empty"><Inbox /><div>Zatím žádná aktivita.</div></div>;
  return (
    <ul className="list">
      {items.map((a) => {
        const isCert = a.kind === "cert-check";
        const to = isCert ? "/moduly/certifikaty" : `/moduly/diagnostika-metrik?id=${a.id}`;
        let result;
        if (a.status === "running") result = <span className="pill running"><Loader2 className="spin" /> Běží</span>;
        else if (a.status === "error") result = <span className="pill error">Chyba</span>;
        else if (isCert) {
          const s = a.summary || {};
          result = s.fail || s.error
            ? <span className="pill fail">{(s.fail || 0) + (s.error || 0)} chyb</span>
            : s.warn ? <span className="pill warn">{s.warn} varování</span> : <span className="pill pass">V pořádku</span>;
        } else result = <span className={`pill ${a.confidence || ""}`}>{rootCauseLabel(a.root_cause)}</span>;
        return (
          <li key={`${a.kind}-${a.id}`}>
            <Link to={to} className="list-item clickable">
              <div className={`kpi-icon ${isCert ? "" : "violet"}`} style={{ width: 34, height: 34 }}>
                {isCert ? <ShieldCheck /> : <Activity />}
              </div>
              <div className="grow">
                <div className="title">{a.title}</div>
                <div className="meta">{isCert ? "Certifikáty" : "Diagnostika metrik"} · {ago(a.at)}</div>
              </div>
              {result}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export default function Home() {
  const { data: ov, error } = useApi("/overview", 10000);
  const { data: status } = useApi("/status", 30000);
  const today = new Date().toLocaleDateString("cs-CZ", { weekday: "long", day: "numeric", month: "long" });

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">{today}</div>
          <h1>Přehled clusteru</h1>
          <p className="lead">Výsledky pravidelných kontrol a poslední vyšetřování agenta na jednom místě.</p>
        </div>
      </div>

      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="grid-3" style={{ marginBottom: 16 }}>
        <CertCard cc={ov?.cert_check} />
        <AgentCard inv={ov?.investigations} />
        <StatusCard status={status} model={ov?.model} />
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Poslední aktivita</h2>
          <span className="sub">Kontroly a dotazy na agenta</span>
        </div>
        <ActivityList items={ov?.activity} />
      </div>
    </>
  );
}
