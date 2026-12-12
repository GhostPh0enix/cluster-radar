import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Bot, ChevronRight, Flame, ScanSearch, ShieldCheck } from "lucide-react";

import { api, useApi } from "../api.js";
import { ago, rootCauseLabel } from "../format.js";
import { PageHead, StatusIcon } from "../ui.jsx";

// Dlaždice modulu: celá je odkaz, hlavní číslo, jeden řádek kontextu.
function Tile({ to, icon: Icon, label, tone, value, unit, meta }) {
  return (
    <Link to={to} className={`tile ${tone || ""}`}>
      <div className="tile-head">
        <Icon className="tile-icon" />
        <span>{label}</span>
        {tone ? <StatusIcon status={tone} /> : null}
      </div>
      <div className="tile-value">{value ?? "–"}{unit ? <small>{unit}</small> : null}</div>
      <div className="tile-meta">{meta || " "}</div>
    </Link>
  );
}

// Detail posledního běhu (pro seznam problémů).
function useRunDetail(id) {
  const [run, setRun] = useState(null);
  useEffect(() => {
    if (!id) return;
    api(`/runs/${id}`).then(setRun).catch(() => setRun(null));
  }, [id]);
  return run;
}

const SC_PROBLEM = {
  service_exists: "Service neexistuje", endpoints_ready: "Bez endpointů", scrape_config_present: "Chybí monitor",
  scrape_port_match: "Port nesedí", selected_by_prometheus: "Prometheus monitor nevybírá", target_active: "Target chybí",
  target_healthy: "Target je down", series_present: "Nechodí data",
};

const CHECK_SHORT = {
  secret_present: "Secret chybí", secret_validity: "Certifikát neplatí", dns_resolve: "DNS", tls_match: "TLS nesedí",
  http_reachable: "HTTP neodpovídá", alert_present: "Chybí alert",
};

function Problems({ certRun, scrapeRun }) {
  const items = [];
  for (const t of certRun?.result?.targets || []) {
    if (t.status === "pass") continue;
    const bad = Object.entries(t.checks || {}).find(([, v]) => v === "fail" || v === "error") ||
      Object.entries(t.checks || {}).find(([, v]) => v === "warn");
    const key = `c-${t.target.host}`;
    if (items.some((i) => i.key === key)) continue; // host s více cíli (Ingress i Gateway) jen jednou
    items.push({ key, status: t.status, name: t.target.host, why: bad ? CHECK_SHORT[bad[0]] || bad[0] : "", to: "/moduly/certifikaty", icon: ShieldCheck });
  }
  for (const s of scrapeRun?.result?.services || []) {
    if (s.status === "pass") continue;
    items.push({
      key: `s-${s.namespace}/${s.service}`, status: s.status, name: `${s.namespace}/${s.service}`,
      why: SC_PROBLEM[s.first_problem] || "Metriky se nesbírají",
      // Předvyplněný dotaz pro agenta (odešle až uživatel).
      to: `/moduly/diagnostika-metrik?q=${encodeURIComponent(`Proč ${s.service} v namespace ${s.namespace} nedává metriky?`)}`, icon: ScanSearch,
    });
  }
  if (!certRun && !scrapeRun) return null;
  return (
    <div className="card">
      <div className="card-head"><h2>Co nefunguje</h2><span className="count">{items.length}</span></div>
      {items.length ? (
        <ul className="list">
          {items.slice(0, 8).map((p) => {
            const Icon = p.icon;
            return (
              <li key={p.key}>
                <Link to={p.to} className="list-item clickable">
                  <StatusIcon status={p.status} />
                  <Icon className="faint" size={16} />
                  <span className="title grow">{p.name}</span>
                  <span className="muted">{p.why}</span>
                  <ChevronRight className="faint" size={16} />
                </Link>
              </li>
            );
          })}
          {items.length > 8 ? <li className="list-item muted">a dalších {items.length - 8}</li> : null}
        </ul>
      ) : <div className="empty">Vše v pořádku.</div>}
    </div>
  );
}

export default function Home() {
  const { data: ov, error } = useApi("/overview", 10000);
  const { data: scrapeRuns } = useApi("/runs?module=scrape-check", 15000);
  const { data: chaosRuns } = useApi("/chaos/runs", 15000);
  const { data: measurements } = useApi("/measurements", 30000);

  const cc = ov?.cert_check;
  const certTone = !cc?.last_run ? null : cc.targets_fail ? "fail" : cc.targets_warn ? "warn" : "pass";

  const scrape = scrapeRuns?.find((r) => r.status === "done");
  const ss = scrape?.summary || {};
  const blind = (ss.fail || 0) + (ss.warn || 0) + (ss.error || 0);
  const scrapeTotal = blind + (ss.pass || 0);

  const inv = ov?.investigations?.last;
  const lastMeasure = measurements?.find((m) => m.status === "done");

  const certRun = useRunDetail(cc?.last_run?.id);
  const scrapeRun = useRunDetail(scrape?.id);

  const chaos = chaosRuns?.find((r) => r.status !== "running");
  const chaosTone = !chaos ? null : chaos.status === "error" ? "error" : chaos.matches_expectation ? "pass" : "warn";

  return (
    <>
      <PageHead title="Přehled" />
      {error ? <div className="banner warn"><AlertTriangle /><span className="grow">{error}</span></div> : null}

      <div className="tiles">
        <Tile
          to="/moduly/certifikaty" icon={ShieldCheck} label="Certifikáty" tone={certTone}
          value={cc?.last_run ? cc.targets_ok : null} unit={cc?.last_run ? `/ ${cc.targets_total} OK` : null}
          meta={cc?.last_run ? ago(cc.last_run.started_at) : "Bez kontroly"}
        />
        <Tile
          to="/moduly/sber-metrik" icon={ScanSearch} label="Metriky" tone={scrape ? (blind ? "fail" : "pass") : null}
          value={scrape ? ss.pass || 0 : null} unit={scrape ? `/ ${scrapeTotal} se sbírá` : null}
          meta={scrape ? ago(scrape.started_at) : "Bez kontroly"}
        />
        <Tile
          to={inv ? `/moduly/diagnostika-metrik?thread=${inv.thread_id || inv.id}` : "/moduly/diagnostika-metrik"} icon={Bot} label="Agent"
          value={lastMeasure ? lastMeasure.summary.correct : null}
          unit={lastMeasure ? `/ ${lastMeasure.summary.evaluated} správně` : null}
          meta={inv ? `Naposledy: ${rootCauseLabel(inv.diagnosis?.root_cause)}` : "Bez dotazu"}
        />
        <Tile
          to="/moduly/rizena-porucha" icon={Flame} label="Porucha" tone={chaosTone}
          value={chaos ? (chaos.result_status === "pass" ? "Alert přišel" : chaos.result_status === "fail" ? "Slepé místo" : "Chyba") : null}
          meta={chaos ? `${chaos.scenario || ""} · ${ago(chaos.started_at)}` : "Bez běhu"}
        />
      </div>

      <Problems certRun={certRun} scrapeRun={scrapeRun} />
    </>
  );
}
