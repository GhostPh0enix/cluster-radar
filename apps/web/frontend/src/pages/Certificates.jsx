import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronRight, Loader2, MessageCircle, Play, Plus, Radar, ShieldCheck, Trash2 } from "lucide-react";

import { api, pollUntilDone, useApi } from "../api.js";
import { AgentChat, AskButton, useAgentChat } from "../chat.jsx";
import { CHECKS, daysLeft, fmtTime } from "../format.js";
import { Kpi, PageHead, RunPicker, StatusIcon, runSummary } from "../ui.jsx";

const SEV = { error: 4, fail: 3, warn: 2, pass: 1, skip: 0 };
const ORDER = { fail: 0, error: 0, warn: 1, pass: 2, skip: 3 };
const worst = (a, b) => ((SEV[b] ?? -1) > (SEV[a] ?? -1) ? b : a);
const DEFAULT_EXAMPLES = [
  "Proč pay.gphoenix.eu hází SSL chybu?",
  "Za jak dlouho vyprší status.gphoenix.eu?",
  "Co znamená ResolvedRefs=False u listeneru?",
];

// Řádek tabulky = sledovaný host. Výsledek z vybraného běhu (host může mít víc cílů, např. Ingress i Gateway).
function hostRow(w, result) {
  const targets = (result?.targets || []).filter((t) => t.target?.host === w.host);
  const findings = (result?.findings || []).filter((f) => f.target?.host === w.host);
  const checks = {};
  let status = null;
  for (const t of targets) {
    status = worst(status, t.status);
    for (const [k, v] of Object.entries(t.checks || {})) checks[k] = worst(checks[k], v);
  }
  const certificate = targets.find((t) => t.certificate)?.certificate || null;
  const days = certificate?.days_left ?? daysLeft(findings.find((f) => f.check === "secret_validity"));
  const problem = findings.find((f) => f.status === "fail" || f.status === "error") || findings.find((f) => f.status === "warn");
  return { ...w, targets, findings, checks, status, certificate, days, problem };
}

function Certificate({ c }) {
  return (
    <div className="cert-box facts">
      <span className="muted">Vydavatel</span><span>{c.issuer}{c.self_signed ? " (self-signed)" : ""}</span>
      <span className="muted">SAN</span><span className="mono">{(c.san || []).join(", ") || "–"}</span>
      <span className="muted">Platnost</span>
      <span>{fmtTime(c.not_before)} – {fmtTime(c.not_after)} · <b>{c.days_left} d</b></span>
      {c.sha256 ? <><span className="muted">SHA-256</span><span className="mono faint">{c.sha256.slice(0, 32)}…</span></> : null}
    </div>
  );
}

function HostRows({ row, open, onToggle, onRemove, onAsk }) {
  return (
    <Fragment>
      <tr className={`clickable row-${row.status || "skip"}`} onClick={onToggle}>
        <td>
          <div className="row-title">
            {open ? <ChevronDown size={16} className="faint" /> : <ChevronRight size={16} className="faint" />}
            <StatusIcon status={row.status || "skip"} title={row.status ? undefined : "Nezkontrolováno"} />
            <span className="host">{row.host}</span>
            {row.port !== 443 ? <span className="faint mono">:{row.port}</span> : null}
          </div>
        </td>
        {CHECKS.map((c) => (
          <td className="center" key={c.id}><StatusIcon status={row.checks[c.id]} title={c.label} /></td>
        ))}
        <td className="num">
          {row.days === null || row.days === undefined ? <span className="faint">–</span> : (
            <span style={{ color: row.days < 0 ? "var(--fail)" : row.days <= 21 ? "var(--warn)" : undefined }}>{row.days} d</span>
          )}
        </td>
        <td className="num" onClick={(e) => e.stopPropagation()}>
          <button className="icon-btn sm" onClick={onRemove} title="Přestat sledovat"><Trash2 /></button>
        </td>
      </tr>
      {open ? (
        <tr className="detail-row">
          <td colSpan={CHECKS.length + 3}>
            {!row.targets.length ? <div className="muted">Zatím nezkontrolováno.</div> : null}
            {row.targets.map((t) => (
              <div key={`${t.target.kind}/${t.target.namespace}/${t.target.name}`} style={{ marginBottom: 8 }}>
                <div className="muted" style={{ marginBottom: 4 }}>
                  {t.target.kind === "Host" ? "Mimo cluster" : `${t.target.kind} ${t.target.namespace}/${t.target.name}`}
                </div>
                {row.findings.filter((f) => f.target?.kind === t.target.kind && f.target?.name === t.target.name).map((f) => (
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
              </div>
            ))}
            {row.certificate ? <Certificate c={row.certificate} /> : null}
            {row.status && row.status !== "pass" ? (
              <button className="btn btn-sm" style={{ marginTop: 10 }} onClick={onAsk}><MessageCircle /> Zeptat se</button>
            ) : null}
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

function AddHost({ onAdd, busy }) {
  const [value, setValue] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const list = value.split(/[\s,;]+/).filter(Boolean);
    if (!list.length) return;
    if (await onAdd(list, "manual")) setValue("");
  };
  return (
    <form className="add-host" onSubmit={submit}>
      <input className="input" placeholder="shop.example.cz" aria-label="Doména" value={value} onChange={(e) => setValue(e.target.value)} />
      <button className="btn" type="submit" disabled={busy || !value.trim()}><Plus /> Přidat</button>
    </form>
  );
}

// Panel „Nalezeno v clusteru“: hosty z Ingress a Gateway, které se zatím nesledují.
function Found({ items, onAdd, busy, error }) {
  const [checked, setChecked] = useState({});
  const selected = items.filter((d) => checked[d.host]).map((d) => d.host);
  const add = async (list) => { if (await onAdd(list, "discovered")) setChecked({}); };
  return (
    <div className="card found">
      <div className="card-head">
        <h2>Nalezeno v clusteru ({items.length})</h2>
        <div className="page-actions">
          <button className="btn btn-sm" disabled={busy || !selected.length} onClick={() => add(selected)}>Přidat vybrané</button>
          <button className="btn btn-sm btn-primary" disabled={busy || !items.length} onClick={() => add(items.map((d) => d.host))}>Přidat vše</button>
        </div>
      </div>
      {error ? <div className="card-body muted">{error}</div> : null}
      <ul className="list">
        {items.map((d) => (
          <li className="list-item" key={d.host}>
            <label>
              <input type="checkbox" checked={!!checked[d.host]} onChange={(e) => setChecked((c) => ({ ...c, [d.host]: e.target.checked }))} />
              <span className="title grow">{d.host}</span>
              <span className="faint">{d.kind} {d.namespace}/{d.name}</span>
            </label>
          </li>
        ))}
        {!items.length && !error ? <li className="list-item muted">Všechny nalezené hosty sledujete.</li> : null}
      </ul>
    </div>
  );
}

export default function Certificates() {
  const { data: hosts, reload: reloadHosts } = useApi("/cert/hosts");
  const { data: runs, reload: reloadRuns } = useApi("/runs?module=cert-check");
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState({});
  const [showFound, setShowFound] = useState(false);
  const chat = useAgentChat();

  useEffect(() => {
    if (!selectedId && runs?.length) setSelectedId((runs.find((r) => r.status === "done") || runs[0]).id);
  }, [runs, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api(`/runs/${selectedId}`).then(setRun).catch((e) => setError(e.message));
  }, [selectedId]);

  // Počká na běh a ukáže jeho výsledek (Spustit, přidání domény, přidání z chatu).
  async function followRun(id) {
    setBusy(true);
    setError(null);
    try {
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

  async function startRun() {
    try {
      const { run_id: id } = await api("/runs/cert-check", { method: "POST" });
      await followRun(id);
    } catch (e) {
      setError(e.message);
    }
  }

  // Odpověď v chatu přidala doménu do sledovaných (spec 52): načíst seznam a ukázat její kontrolu.
  const followed = useRef(new Set());
  const onChat = useCallback((m) => {
    const items = (m?.auto_added || []).filter((a) => a.kind === "host");
    if (!items.length) return;
    reloadHosts();
    const next = items.find((a) => a.watched && a.run_id && !followed.current.has(a.run_id));
    if (next) {
      followed.current.add(next.run_id);
      followRun(next.run_id);
    }
  }, [reloadHosts]); // eslint-disable-line react-hooks/exhaustive-deps

  // Přidání domén: uloží a rovnou je zkontroluje.
  async function addHosts(list, source) {
    setSaving(true);
    setError(null);
    try {
      await api("/cert/hosts", { method: "POST", body: { hosts: list, source } });
      await reloadHosts();
      setShowFound(false);
      startRun();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function removeHost(host) {
    try {
      await api(`/cert/hosts/${encodeURIComponent(host)}`, { method: "DELETE" });
      reloadHosts();
    } catch (e) {
      setError(e.message);
    }
  }

  const watched = useMemo(() => hosts?.watched || [], [hosts]);
  const found = (hosts?.discovered || []).filter((d) => !d.watched);
  const rows = useMemo(
    () => watched.map((w) => hostRow(w, run?.result)).sort((a, b) => (ORDER[a.status] ?? 3) - (ORDER[b.status] ?? 3)),
    [watched, run],
  );
  const count = (s) => rows.filter((r) => s.includes(r.status)).length;
  const openRow = rows.find((r) => open[r.host]);

  // Kontext pro agenta: co je v tabulce (stav a první problém) a rozbalený host.
  const brief = (r) => ({ host: r.host, status: r.status || "nezkontrolováno", days_left: r.days ?? null, problem: r.problem?.message || null });
  const context = { hosts: rows.slice(0, 20).map(brief), ...(openRow ? { selected: brief(openRow) } : {}) };
  const examples = [
    ...rows.filter((r) => r.status === "fail" || r.status === "error").slice(0, 2).map((r) => `Proč ${r.host} hlásí chybu certifikátu?`),
    ...rows.filter((r) => r.status === "warn").slice(0, 1).map((r) => `Za jak dlouho vyprší ${r.host}?`),
  ];
  const askAbout = (r) => chat.open(`Proč ${r.host} hlásí chybu certifikátu?`, { context: { ...context, selected: brief(r) } });

  return (
    <>
      <PageHead
        title="Certifikáty"
        info="Sledované domény: u hostu v clusteru (Ingress, Gateway API) ověří Secret, platnost a SAN, DNS, že server vrací stejný certifikát, HTTP a alert na vypršení. U domény mimo cluster jen DNS, certifikát serveru a HTTP. Řádek rozkliknete pro důkazy a certifikát."
      >
        <AskButton onClick={() => chat.open()} />
        <RunPicker runs={runs} selectedId={selectedId} onSelect={setSelectedId} describe={runSummary} />
        <button className="btn btn-primary" onClick={startRun} disabled={busy || !watched.length}>
          {busy ? <Loader2 className="spin" /> : <Play />} {busy ? "Kontroluji…" : "Spustit"}
        </button>
      </PageHead>

      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      {!hosts ? (
        <div className="empty"><Loader2 className="spin" /></div>
      ) : !watched.length ? (
        <>
          <div className="card empty-hosts" style={{ marginBottom: 16 }}>
            <ShieldCheck />
            <div className="muted">Zatím nesledujete žádnou doménu</div>
            <AddHost onAdd={addHosts} busy={saving} />
          </div>
          <Found items={found} onAdd={addHosts} busy={saving} error={hosts.discovery_error} />
        </>
      ) : (
        <>
          <div className="toolbar" style={{ marginBottom: 16 }}>
            <div className="kpis" style={{ margin: 0 }}>
              <Kpi label="V pořádku" value={count(["pass"])} />
              <Kpi label="Varování" value={count(["warn"])} tone="warn" />
              <Kpi label="Chyby" value={count(["fail", "error"])} tone="fail" />
            </div>
            <div style={{ flex: 1 }} />
            <AddHost onAdd={addHosts} busy={saving} />
            {found.length ? (
              <button className={`btn ${showFound ? "on" : ""}`} onClick={() => setShowFound(!showFound)} title="Nalezeno v clusteru">
                <Radar /> {found.length}
              </button>
            ) : null}
          </div>

          {showFound ? <Found items={found} onAdd={addHosts} busy={saving} error={hosts.discovery_error} /> : null}

          <div className="card" style={{ overflow: "hidden" }}>
            <div style={{ overflowX: "auto" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Host</th>
                    {CHECKS.map((c) => <th className="center" key={c.id} title={c.label}>{c.short}</th>)}
                    <th className="num">Vyprší za</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <HostRows
                      key={r.host}
                      row={r}
                      open={!!open[r.host]}
                      onToggle={() => setOpen((o) => ({ ...o, [r.host]: !o[r.host] }))}
                      onRemove={() => removeHost(r.host)}
                      onAsk={() => askAbout(r)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      <AgentChat chat={chat} page="certifikaty" context={context} examples={examples.length ? examples : DEFAULT_EXAMPLES}
                 onChange={onChat} />
    </>
  );
}
