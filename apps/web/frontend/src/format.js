// Texty a formátování pro UI.

export const CHECKS = [
  { id: "secret_present", short: "Secret", label: "Secret existuje" },
  { id: "secret_validity", short: "Platnost", label: "Platnost certifikátu" },
  { id: "dns_resolve", short: "DNS", label: "DNS záznam" },
  { id: "tls_match", short: "TLS", label: "TLS certifikát sedí" },
  { id: "http_reachable", short: "HTTP", label: "HTTP odpovídá" },
  { id: "alert_present", short: "Alert", label: "Existuje alert na vypršení (CC6)" },
];

export const STATUS = {
  pass: "V pořádku",
  warn: "Varování",
  fail: "Chyba",
  error: "Nešlo ověřit",
  skip: "Přeskočeno",
  running: "Běží",
  done: "Hotovo",
};

export const CONFIDENCE = { high: "Vysoká jistota", medium: "Střední jistota", low: "Nízká jistota" };

export const ROOT_CAUSES = {
  no_problem: "Bez problému",
  no_scrape_config: "Chybí ServiceMonitor",
  monitor_selector_mismatch: "Selector monitoru nesedí na Service",
  monitor_port_mismatch: "Port v monitoru neexistuje",
  monitor_not_selected_by_prometheus: "Prometheus monitor nevybírá",
  wrong_metrics_path: "Špatná cesta k metrikám",
  app_not_exposing_metrics: "Aplikace metriky nevystavuje",
  network_policy_drop: "NetworkPolicy zahazuje provoz",
  kyverno_policy: "Kyverno politika blokuje provoz",
  scrape_timeout: "Scrape nestihne timeout",
  no_endpoints: "Service nemá endpointy",
  unknown: "Příčinu se nepodařilo určit",
};

export const rootCauseLabel = (rc) => ROOT_CAUSES[rc] || rc || "–";

export function fmtTime(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  return d.toLocaleString("cs-CZ", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function ago(iso) {
  if (!iso) return "–";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "před chvílí";
  if (s < 3600) return `před ${Math.round(s / 60)} min`;
  if (s < 86400) return `před ${Math.round(s / 3600)} h`;
  return `před ${Math.round(s / 86400)} d`;
}

export function daysLeft(finding) {
  const m = /(\d+)\s*dn/.exec(finding?.message || "") || /days_left=(\d+)/.exec(JSON.stringify(finding?.evidence || ""));
  return m ? Number(m[1]) : null;
}
