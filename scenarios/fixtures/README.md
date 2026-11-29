# Fixtures ze scénářů S00–S10 (pro scrape-check bez přístupu ke clusteru)

Snímek z cloud clusteru, export 29. 11. 2026 (`EXPORTED_AT`). Jen čtená data, **žádné Secrety**.
Slouží k vývoji a unit testům `apps/scrape-check` (spec 30) bez přístupu ke clusteru: mock Kubernetes API a Prometheus
API vrací tyto soubory.

## Obsah

| Soubor | Zdroj | Pro kontrolu |
|---|---|---|
| `Sxx/namespace.json` | `kubectl get ns scn-xx` (jen jméno a labely) | SC5 (namespaceSelector) |
| `Sxx/services.json` | `kubectl -n scn-xx get services -o json` | SC1, SC4 |
| `Sxx/endpointslices.json` | `endpointslices.discovery.k8s.io` | SC2 |
| `Sxx/pods.json` | `pods`, zkrácené: labely, kontejnery (porty, args), fáze, podmínky | SC2 evidence |
| `Sxx/servicemonitors.json`, `Sxx/podmonitors.json` | `monitoring.coreos.com` | SC3, SC4, SC5 |
| `Sxx/networkpolicies.json` | `networking.k8s.io` (S07 ruční, S08 od Kyverna) | jen kontext (agent, Hubble) |
| `Sxx/series_query.json` | Prometheus `count(count_over_time({namespace="scn-xx",service="podinfo"}[10m]))` | SC8, **viz pozor níže** |
| `prometheus-cr.json` | `monitoring/kps-kube-prometheus-stack-prometheus` (bez status) | SC5 (`serviceMonitorSelector`, `*NamespaceSelector`) |
| `prometheus-targets.json` | `/api/v1/targets?state=any`, jen targety z namespace `scn-*` | SC6, SC7 (`health`, `lastError`) |

Stav targetů v exportu: S00 up, S05 down (404), S06 down (connection refused), S07–S09 down (context deadline exceeded),
S01–S04 a S10 target nemají. Odpovídá tabulce ve spec 30.

## Pozor (zjištěno při exportu)

- **SC8 podle spec 30 dává falešné výsledky.** Dotaz `{namespace="scn-01",service="podinfo"}` vrací 3 série i pro S01,
  kde Prometheus podinfo vůbec nescrapuje. Série pochází z kube-state-metrics (mají label `service` i `namespace`).
  Dotaz je potřeba omezit na sběr z aplikace, např. `up{namespace="…",service="…"}` nebo filtrovat `job`/`instance`
  podle targetu z SC6. Doporučuji upravit spec 30.
- U S00 a S05–S09 Prometheus stejný dotaz odmítl (HTTP 400 přes API proxy), proto pro ně `series_query.json` chybí.
  Široký selektor bez jména metriky je drahý. Další důvod dotaz zúžit.
- IP adresy podů a čísla verzí se po restartu změní. Testy by neměly porovnávat konkrétní IP.

Nový export: požádat Jakuba (přístup do clusteru má jen on), skript je v historii commitu, který tento adresář přidal.
