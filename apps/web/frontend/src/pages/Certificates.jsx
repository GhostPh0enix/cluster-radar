import { Fragment, useEffect, useState } from "react";
import {
  AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Globe, Loader2, Minus, Play, ShieldCheck, XCircle,
} from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { CHECKS, STATUS, daysLeft, fmtTime } from "../format.js";

const CHECK_ICON = { pass: CheckCircle2, warn: AlertTriangle, fail: XCircle, error: XCircle, skip: Minus };

function CheckIcon({ status }) {
  const Icon = CHECK_ICON[status] || Minus;
  return <span className={`check-icon ${status || "skip"}`} title={STATUS[status] || "–"}><Icon /></span>;
}

function Kpi({ label, value, icon: Icon, cls = "", hint }) {
  return (
    <div className="card card-pad">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div className="muted" style={{ fontWeight: 600 }}>{label}</div>
        <div className={`kpi-icon ${cls}`}><Icon /></div>
      </div>
      <div className="big" style={{ marginTop: 6 }}>{value}</div>
      {hint ? <div className="muted" style={{ fontSize: 12.5, marginTop: 4 }}>{hint}</div> : null}
    </div>
  );
}

function TargetRows({ target, findings, open, onToggle }) {
  const host = target.target.host;
  const own = findings.filter((f) => f.target?.host === host);
  const validity = own.find((f) => f.check === "secret_validity");
  const days = daysLeft(validity);
  return (
    <Fragment>
      <tr className="clickable" onClick={onToggle}>
        <td>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {open ? <ChevronDown size={16} className="muted" /> : <ChevronRight size={16} className="muted" />}
            <div>
              <div className="host">{host}</div>
              <div className="muted" style={{ fontSize: 12.5 }}>
                {target.target.kind} {target.target.namespace}/{target.target.name}
              </div>
            </div>
          </div>
        </td>
        <td><span className={`pill ${target.status}`}>{STATUS[target.status]}</span></td>
        {CHECKS.map((c) => (
          <td className="center" key={c.id}><CheckIcon status={target.checks?.[c.id]} /></td>
        ))}
        <td>
          {days === null ? <span className="faint">–</span> : (
            <span style={{ fontWeight: 600, color: days <= 21 ? "var(--warn)" : "var(--ink-strong)" }}>{days} dní</span>
          )}
        </td>
      </tr>
      {open ? (
        <tr className="detail-row">
          <td colSpan={8}>
            {own.map((f) => (
              <div className="finding" key={f.check}>
                <div><span className={`pill ${f.status}`}>{CHECKS.find((c) => c.id === f.check)?.short || f.check}</span></div>
                <div>
                  <div style={{ color: "var(--ink-strong)", fontWeight: 500 }}>{f.message}</div>
                  {(f.evidence || []).map((e, i) => (
                    <div key={i} className="mono muted" style={{ marginTop: 3 }}>
                      [{e.source}] {e.query} → {e.result}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

export default function Certificates() {
  const { data: runs, reload: reloadRuns } = useApi("/runs?module=cert-check");
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});

  // Výchozí výběr: poslední dokončený běh.
  useEffect(() => {
    if (!selectedId && runs?.length) {
      const done = runs.find((r) => r.status === "done") || runs[0];
      setSelectedId(done.id);
    }
  }, [runs, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api(`/runs/${selectedId}`).then(setRun).catch((e) => setError(e.message));
  }, [selectedId]);

  async function startRun() {
    setBusy(true);
    setError(null);
    try {
      const { run_id: id } = await api("/runs/cert-check", { method: "POST" });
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

  const result = run?.result;
  const targets = result?.targets || [];
  const findings = result?.findings || [];
  const count = (s) => targets.filter((t) => s.includes(t.status)).length;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Modul 1</div>
          <h1>Kontrola certifikátů</h1>
          <p className="lead">Pro každý TLS host z Ingress a Gateway API: Secret, platnost, DNS, TLS a HTTP.</p>
        </div>
        <button className="btn btn-primary" onClick={startRun} disabled={busy}>
          {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Spustit kontrolu"}
        </button>
      </div>

      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="grid-4" style={{ marginBottom: 16 }}>
        <Kpi label="Hosty" value={targets.length} icon={Globe} cls="info" hint={run ? `Kontrola ${fmtTime(run.started_at)}` : "–"} />
        <Kpi label="V pořádku" value={count(["pass"])} icon={CheckCircle2} hint="Všech 5 kontrol prošlo" />
        <Kpi label="Varování" value={count(["warn"])} icon={AlertTriangle} cls="warn" hint="Např. brzy vyprší" />
        <Kpi label="Chyby" value={count(["fail", "error"])} icon={XCircle} cls="fail" hint="Kontrola neprošla" />
      </div>

      <div className="grid-2" style={{ gridTemplateColumns: "minmax(0, 3fr) minmax(0, 1fr)" }}>
        <div className="card" style={{ overflow: "hidden" }}>
          <div className="card-head">
            <h2>Výsledek kontroly</h2>
            <span className="sub">Klikněte na řádek pro detail a důkazy</span>
          </div>
          {targets.length ? (
            <div style={{ overflowX: "auto" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Host</th>
                    <th>Stav</th>
                    {CHECKS.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
                    <th>Expirace</th>
                  </tr>
                </thead>
                <tbody>
                  {targets.map((t) => (
                    <TargetRows
                      key={t.target.host}
                      target={t}
                      findings={findings}
                      open={!!open[t.target.host]}
                      onToggle={() => setOpen((o) => ({ ...o, [t.target.host]: !o[t.target.host] }))}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty"><ShieldCheck /><div>{runs ? "Zatím žádný výsledek. Spusťte kontrolu." : "Načítám…"}</div></div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>Historie</h2></div>
          <ul className="list">
            {(runs || []).slice(0, 12).map((r) => {
              const s = r.summary || {};
              return (
                <li
                  key={r.id}
                  className={`list-item clickable ${r.id === selectedId ? "selected" : ""}`}
                  onClick={() => r.status !== "running" && setSelectedId(r.id)}
                >
                  <div className="grow">
                    <div className="title" style={{ fontSize: 13 }}>{fmtTime(r.started_at)}</div>
                    <div className="meta">{r.trigger === "schedule" ? "Plánovaná" : "Ruční"}</div>
                  </div>
                  {r.status === "running" ? <span className="pill running"><Loader2 className="spin" /></span>
                    : r.status === "error" ? <span className="pill error">Chyba</span>
                      : s.fail || s.error ? <span className="pill fail">{(s.fail || 0) + (s.error || 0)}</span>
                        : s.warn ? <span className="pill warn">{s.warn}</span> : <span className="pill pass">OK</span>}
                </li>
              );
            })}
            {runs && !runs.length ? <li className="empty">Žádné běhy.</li> : null}
          </ul>
        </div>
      </div>
    </>
  );
}
