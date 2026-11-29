// Testovací scénáře nasazené v clusteru (repo: scenarios/). Správné odpovědi pro lidi, agent je nevidí.
// Metriky: spec 31 (S00–S10, namespace scn-NN). Certifikáty: scenarios/C-cert-check (namespace scn-cert).

export const METRIC_SCENARIOS = [
  {
    id: "S00", ns: "scn-00", set: "dev", title: "Kontrolní vzorek",
    broken: "Nic. Aplikace podinfo, Service i ServiceMonitor jsou v pořádku.",
    rootCause: "no_problem",
    signals: "Target je v Prometheu up = 1.",
    fix: "Není co opravovat. Ověří, že agent nevymýšlí problémy.",
  },
  {
    id: "S01", ns: "scn-01", set: "dev", title: "Chybí ServiceMonitor",
    broken: "V namespace není žádný ServiceMonitor, Prometheus o službě neví.",
    rootCause: "no_scrape_config",
    signals: "Žádný target pro scn-01, žádný ServiceMonitor ani PodMonitor.",
    fix: "Vytvořit ServiceMonitor s labelem release: kps.",
  },
  {
    id: "S02", ns: "scn-02", set: "dev", title: "Selector monitoru nesedí",
    broken: "ServiceMonitor hledá Service s labelem app: pod-info, Service má app: podinfo.",
    rootCause: "monitor_selector_mismatch",
    signals: "ServiceMonitor existuje, ale nevybere žádnou Service, target chybí.",
    fix: "Opravit spec.selector v ServiceMonitoru na app: podinfo.",
  },
  {
    id: "S03", ns: "scn-03", set: "test", title: "Port v monitoru neexistuje",
    broken: "Monitor scrapuje port metrics, Service má jen port http.",
    rootCause: "monitor_port_mismatch",
    signals: "Monitor vybere Service, ale endpoint s portem metrics neexistuje.",
    fix: "V ServiceMonitoru port: http (nebo přidat port do Service).",
  },
  {
    id: "S04", ns: "scn-04", set: "test", title: "Prometheus monitor nevybírá",
    broken: "ServiceMonitor nemá label release: kps, Prometheus ho ignoruje.",
    rootCause: "monitor_not_selected_by_prometheus",
    signals: "Monitor i Service jsou v pořádku, ale serviceMonitorSelector Promethea ho nevybere.",
    fix: "Přidat label release: kps.",
  },
  {
    id: "S05", ns: "scn-05", set: "dev", title: "Špatná cesta k metrikám",
    broken: "Monitor má path: /metric, aplikace vrací metriky na /metrics.",
    rootCause: "wrong_metrics_path",
    signals: "Target je down, lastError: 404 Not Found.",
    fix: "Opravit path na /metrics.",
  },
  {
    id: "S06", ns: "scn-06", set: "test", title: "Aplikace metriky nevystavuje",
    broken: "Service a monitor míří na port 9797, kde aplikace nic neposlouchá.",
    rootCause: "app_not_exposing_metrics",
    signals: "Target down, connection refused.",
    fix: "Spustit podinfo s --port-metrics=9797, nebo scrapovat port http.",
  },
  {
    id: "S07", ns: "scn-07", set: "dev", title: "NetworkPolicy zahazuje provoz",
    broken: "NetworkPolicy pustí na port 9898 všechny namespace kromě monitoring.",
    rootCause: "network_policy_drop",
    signals: "Target down (context deadline exceeded), Hubble: DROPPED z monitoring.",
    fix: "Povolit ingress z namespace monitoring na port 9898.",
  },
  {
    id: "S08", ns: "scn-08", set: "test", title: "Kyverno vytvoří default-deny",
    broken: "Kyverno GeneratingPolicy vygeneruje default-deny NetworkPolicy v namespace s labelem cr-scenario: s08.",
    rootCause: "kyverno_policy",
    signals: "Jako S07, ale NetworkPolicy má labely Kyverna. Příčina je politika, ne ruční NetworkPolicy.",
    fix: "Upravit politiku Kyverno nebo výjimku pro monitoring.",
  },
  {
    id: "S09", ns: "scn-09", set: "dev", title: "Scrape nestihne timeout",
    broken: "Aplikace odpovídá za 12–13 s, scrapeTimeout je 10 s.",
    rootCause: "scrape_timeout",
    signals: "Target down (context deadline exceeded), Hubble: FORWARDED (síť je v pořádku).",
    fix: "Zvýšit scrapeTimeout nebo zrychlit /metrics.",
  },
  {
    id: "S10", ns: "scn-10", set: "dev", title: "Service nemá endpointy",
    broken: "Service má selector app: podinfo-v2, žádný pod ho nemá.",
    rootCause: "no_endpoints",
    signals: "EndpointSlice je prázdný, target v Prometheu chybí.",
    fix: "Opravit selector Service na app: podinfo.",
  },
].map((s) => ({ ...s, question: `Ze služby podinfo v namespace ${s.ns} nechodí metriky. Proč?` }));

const SSLIP = "78-128-235-166.sslip.io";

// Očekávání: secret_present, secret_validity, dns_resolve, tls_match, http_reachable
export const CERT_SCENARIOS = [
  {
    id: "C00", host: `cc-ok.${SSLIP}`, source: "Gateway radar / https-cc-ok", title: "Kontrolní vzorek",
    setup: "Self-signed certifikát na 90 dní, Gateway ho vrací, backend odpovídá.",
    expect: { secret_present: "pass", secret_validity: "pass", dns_resolve: "pass", tls_match: "pass", http_reachable: "pass", alert_present: "pass" },
    result: "pass",
  },
  {
    id: "C01", host: `cc-expiring.${SSLIP}`, source: "Gateway radar / https-cc-expiring", title: "Certifikát brzy vyprší",
    setup: "Certifikát vyprší za 10 dní (počítá se od posledního syncu).",
    expect: { secret_present: "pass", secret_validity: "warn", dns_resolve: "pass", tls_match: "pass", http_reachable: "pass", alert_present: "pass" },
    result: "warn",
  },
  {
    id: "C02", host: `cc-expired.${SSLIP}`, source: "Gateway radar / https-cc-expired", title: "Certifikát vypršel",
    setup: "Certifikát v Secretu vypršel před 2 dny. Envoy Gateway vypršený certifikát odmítne (listener ResolvedRefs=False), host proto vůbec nefunguje.",
    expect: { secret_present: "pass", secret_validity: "fail", dns_resolve: "pass", tls_match: "fail", http_reachable: "fail", alert_present: "pass" },
    result: "fail",
  },
  {
    id: "C03", host: `cc-wrongsan.${SSLIP}`, source: "Gateway radar / https-cc-wrongsan", title: "Host není v certifikátu",
    setup: "Certifikát je platný, ale vystavený pro shop.example.com.",
    expect: { secret_present: "pass", secret_validity: "fail", dns_resolve: "pass", tls_match: "pass", http_reachable: "pass", alert_present: "pass" },
    result: "fail",
  },
  {
    id: "C04", host: `cc-mismatch.${SSLIP}`, source: "Ingress legacy-mismatch", title: "Server vrací jiný certifikát",
    setup: "Secret z Ingressu je platný a host je v SAN, ale Gateway na tomto hostu vrací jiný certifikát. Stejný host je i v listeneru Gateway, ten cíl projde.",
    expect: { secret_present: "pass", secret_validity: "pass", dns_resolve: "pass", tls_match: "fail", http_reachable: "pass", alert_present: "pass" },
    result: "fail",
  },
  {
    id: "C05", host: `cc-503.${SSLIP}`, source: "Gateway radar / https-cc-503", title: "Backend bez endpointů",
    setup: "Certifikát je v pořádku, ale HTTPRoute vede na Service bez podů. Envoy vrací 503.",
    expect: { secret_present: "pass", secret_validity: "pass", dns_resolve: "pass", tls_match: "pass", http_reachable: "fail", alert_present: "pass" },
    result: "fail",
  },
  {
    id: "C06", host: `cc-nosecret.${SSLIP}`, source: "Ingress missing-secret", title: "Secret neexistuje",
    setup: "Ingress odkazuje na Secret cc-nosecret-tls, který neexistuje. Host nemá listener, spojení selže.",
    expect: { secret_present: "fail", secret_validity: "skip", dns_resolve: "pass", tls_match: "skip", http_reachable: "fail", alert_present: "warn" },
    result: "fail",
  },
  {
    id: "C07", host: "cc-nodns.cluster-radar.invalid", source: "Ingress no-dns", title: "Host se nepřeloží",
    setup: "Doména .invalid nemá DNS záznam.",
    expect: { secret_present: "pass", secret_validity: "pass", dns_resolve: "fail", tls_match: "skip", http_reachable: "skip", alert_present: "pass" },
    result: "fail",
  },
];
