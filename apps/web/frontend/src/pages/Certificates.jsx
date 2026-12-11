import { Fragment, useEffect, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronRight, Loader2, Play, ShieldCheck } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { CHECKS, daysLeft } from "../format.js";
import { Kpi, PageHead, RunPicker, StatusIcon, runSummary } from "../ui.jsx";

const ORDER = { fail: 0, error: 0, warn: 1, pass: 2 };

function TargetRows({ target, findings, open, onToggle }) {
  const host = target.target.host;
  const own = findings.filter((f) => f.target?.host === host);
  const days = daysLeft(own.find((f) => f.check === "secret_validity"));
  return (
    <Fragment>
      <tr className={`clickable row-${target.status}`} onClick={onToggle}>
        <td>
          <div className="row-title">
            {open ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />}
            <StatusIcon status={target.status} />
            <span className="host">{host}</span>
          </div>
        </td>
        {CHECKS.map((c) => (
          <td className="center" key={c.id}><StatusIcon status={target.checks?.[c.id]} title={c.label} /></td>
        ))}
        <td className="num">
          {days === null ? <span className="faint">–</span> : (
            <span style={{ color: days <= 21 ? "var(--warn)" : undefined }}>{days} d</span>
          )}
        </td>
      </tr>
      {open ? (
        <tr className="detail-row">
          <td colSpan={CHECKS.length + 2}>
            <div className="muted" style={{ marginBottom: 6 }}>
              {target.target.kind} {target.target.namespace}/{target.target.name}
            </div>
            {own.map((f) => (
              <div className="finding" key={f.check}>
                <div><StatusIcon status={f.status} /> <b>{CHECKS.find((c) => c.id === f.check)?.short || f.check}</b></div>
                <div>
                  <div>{f.message}</div>
                  {(f.evidence || []).map((e, i) => (
                    <div key={i} className="mono faint" style={{ marginTop: 3 }}>[{e.source}] {e.query} → {e.result}</div>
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

  useEffect(() => {
    if (!selectedId && runs?.length) setSelectedId((runs.find((r) => r.status === "done") || runs[0]).id);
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
  const targets = [...(result?.targets || [])].sort((a, b) => (ORDER[a.status] ?? 0) - (ORDER[b.status] ?? 0));
  const findings = result?.findings || [];
  const count = (s) => targets.filter((t) => s.includes(t.status)).length;

  return (
    <>
      <PageHead
        title="Certifikáty"
        info="Pro každý TLS host z Ingress a Gateway API ověří: Secret existuje, certifikát platí a obsahuje host, DNS se přeloží, server vrací stejný certifikát, HTTP odpovídá a existuje alert na vypršení. Řádek rozkliknete pro důkazy."
      >
        <RunPicker runs={runs} selectedId={selectedId} onSelect={setSelectedId} describe={runSummary} />
        <button className="btn btn-primary" onClick={startRun} disabled={busy}>
          {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Spustit"}
        </button>
      </PageHead>

      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="kpis">
        <Kpi label="V pořádku" value={count(["pass"])} />
        <Kpi label="Varování" value={count(["warn"])} tone="warn" />
        <Kpi label="Chyby" value={count(["fail", "error"])} tone="fail" />
      </div>

      <div className="card" style={{ overflow: "hidden" }}>
        {targets.length ? (
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Host</th>
                  {CHECKS.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
                  <th className="num">Vyprší za</th>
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
          <div className="empty"><ShieldCheck /><div>{runs ? "Zatím bez kontroly." : "Načítám…"}</div></div>
        )}
      </div>
    </>
  );
}
