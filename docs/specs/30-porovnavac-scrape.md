# 30 – Porovnávač scrape

**Osoba:** Jana · **Aplikace:** `apps/scrape-check`

**Cíl:** Pro jednu Service deterministicky projít cestu sběru metrik. Výsledek jsou vodítka pro agenta. Porovnávač neurčuje příčinu.

## Rozhraní

- MCP nástroj: `scrape_check(namespace: str, service: str)` → JSON běhu (spec 01)
- CLI: `scrape-check --namespace X --service Y` → stejný JSON na stdout
- HTTP pro web (spec 50, port 8080 stejně jako MCP na `/mcp`): `POST /api/v1/check` s tělem
  `{"namespace": "X", "service": "Y"}` → stejný JSON běhu, `GET /healthz`. Web volá službu po jedné kvůli seznamu služeb.
- Proměnné: `PROMETHEUS_URL` (výchozí `http://kps-kube-prometheus-stack-prometheus.monitoring:9090`), `PROMETHEUS_CR` (výchozí `monitoring/kps-kube-prometheus-stack-prometheus`)
- RBAC: `get`, `list` na `services`, `endpointslices`, `pods`, `namespaces`, `servicemonitors`, `podmonitors`, `prometheuses`. **Ne** `secrets`.

## Kontroly

Spustí se všechny. Pokud kontrola nemá vstup z předchozí, dostane `skip`.

| ID | Kontrola | fail, když | Evidence |
|---|---|---|---|
| SC1 `service_exists` | Service existuje | neexistuje | – |
| SC2 `endpoints_ready` | EndpointSlices mají ≥ 1 ready adresu | 0 adres | selector Service, labely podů v ns |
| SC3 `scrape_config_present` | Existuje ServiceMonitor, jehož `selector` odpovídá labelům Service a `namespaceSelector` pokrývá ns. Nebo PodMonitor, který odpovídá podům. | nic neodpovídá | **Všechny** monitory v ns a jejich selektory. `message` rozliší „žádný monitor“ a „monitor existuje, selector neodpovídá“. |
| SC4 `scrape_port_match` | `endpoints[].port` monitoru existuje jako název portu Service | neexistuje | porty Service, port v monitoru |
| SC5 `selected_by_prometheus` | Labely monitoru odpovídají `serviceMonitorSelector` / `podMonitorSelector` a ns odpovídá `*NamespaceSelector` z Prometheus CR | neodpovídá | selektory z CR, labely monitoru |
| SC6 `target_active` | `/api/v1/targets`: aktivní target s `namespace` a `service` | žádný | – |
| SC7 `target_healthy` | `health == "up"` | `down` | **`lastError`**, `lastScrape`, `scrapeUrl` |
| SC8 `series_present` | `count(count_over_time({namespace="<ns>",service="<svc>"}[10m])) > 0` | 0 | dotaz a výsledek |

Anotace `prometheus.io/scrape: "true"` bez monitoru: SC3 `warn`, message „kps anotace nečte“.

## Testy

Na scénářích ze spec 31. Očekávaná první kontrola s `fail`:

| Scénář | První fail | Poznámka |
|---|---|---|
| S00 | – | vše `pass` |
| S01 | SC3 | žádný monitor |
| S02 | SC3 | monitor existuje, selector neodpovídá |
| S03 | SC4 | |
| S04 | SC5 | |
| S05 | SC7 | `lastError` obsahuje 404 |
| S06 | SC7 | `lastError` obsahuje connection refused |
| S07, S08, S09 | SC7 | `lastError` = context deadline exceeded u všech tří |
| S10 | SC2 | |

S07, S08 a S09 vypadají pro porovnávač stejně. Rozliší je až agent (Hubble, Kyverno). To je hlavní argument pro AI v prezentaci.

## Mimo rozsah

Hubble, Kyverno, logy podů (to dělá agent). Logy a alerty jako signál (pozdější rozšíření).

## Úkoly

- [x] SC1–SC8
- [x] MCP server + CLI
- [x] Testy na S00–S10 (tabulka výše)
- [x] Dockerfile, README, RBAC v README
- [x] HTTP `POST /api/v1/check` pro web
- [x] Baseline bez agenta na sadě test: 3/4 (`docs/results/baseline.csv`, S08 Kyverno ne)
