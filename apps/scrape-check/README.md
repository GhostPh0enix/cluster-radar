# scrape-check

Modul 2 Cluster Radaru – porovnávač scrape. Spec: `docs/specs/30-porovnavac-scrape.md`, výstup podle `docs/specs/01-kontrakt-nalez.md`.

Pro jednu Service deterministicky projde cestu sběru metrik v pevném pořadí:
`service_exists` (SC1) → `endpoints_ready` (SC2) → `scrape_config_present` (SC3) → `scrape_port_match` (SC4) →
`selected_by_prometheus` (SC5) → `target_active` (SC6) → `target_healthy` (SC7) → `series_present` (SC8).
Bez AI. V clusteru nic nemění, Secrety nečte. Výsledek jsou vodítka pro agenta, ne příčina.

- Port `8080`: MCP (streamable HTTP) `/mcp` s nástrojem `scrape_check(namespace, service)`, `GET /healthz`.
- HTTP pro web (stránka Sběr metrik): `POST /api/v1/check` s tělem `{"namespace": "X", "service": "Y"}` → stejný JSON běhu,
  neplatné jméno = 400.
- CLI: `scrape-check --namespace X --service Y [--compact]` → JSON běhu na stdout, logy na stderr.
  Exit `0` = běh proběhl (bez ohledu na nálezy), `2` = běh nešel provést (např. neplatné jméno).
- Logy: 1 řádek = 1 JSON objekt (server na stdout).

## Proměnné prostředí

| Proměnná | Výchozí | Význam |
|---|---|---|
| `PROMETHEUS_URL` | `http://kps-kube-prometheus-stack-prometheus.monitoring:9090` | Prometheus HTTP API (SC6–SC8) |
| `PROMETHEUS_CR` | `monitoring/kps-kube-prometheus-stack-prometheus` | Prometheus CR `<namespace>/<jméno>` (SC5) |
| `SCRAPE_CHECK_TIMEOUT_S` | `10` | Timeout dotazů na Prometheus |
| `SCRAPE_CHECK_SERIES_WINDOW` | `10m` | Okno pro SC8 |
| `PORT` | `8080` | Port MCP serveru |

Kubernetes: v podu in-cluster config, jinak `~/.kube/config`.

## Spuštění lokálně (bez clusteru, na snímku `scenarios/fixtures`)

```bash
cd apps/scrape-check
uv sync                                    # nebo: python3.12 -m venv .venv && .venv/bin/pip install uv && .venv/bin/uv sync
uv run pytest                              # testy (spec 30, tabulka „Testy“)
uv run scrape-check -n scn-07 -s podinfo --fixtures ../../scenarios/fixtures
uv run scrape-check baseline --out ../../docs/results/baseline.csv   # baseline bez agenta, sada test
```

Proti clusteru (kind nebo cloud): `PROMETHEUS_URL=http://127.0.0.1:9090` (port-forward na Prometheus) a kubeconfig, pak
`uv run scrape-check -n scn-07 -s podinfo`. MCP server: `uv run scrape-check serve`.

Příklad (S07, zkráceno):

```json
{"module": "scrape-check", "summary": {"pass": 6, "warn": 0, "fail": 2, "error": 0, "skip": 0},
 "findings": [ ...,
  {"check": "target_healthy", "status": "fail", "confidence": "high",
   "target": {"kind": "Service", "namespace": "scn-07", "name": "podinfo"},
   "message": "Target je down: Get \"http://10.244.3.109:9898/metrics\": context deadline exceeded",
   "evidence": [{"source": "prometheus", "query": "target http://10.244.3.109:9898/metrics",
                 "result": "health=down; lastError=...context deadline exceeded; lastScrape=...; scrapeTimeout=10s"}]},
  {"check": "series_present", "status": "fail", ...}]}
```

## Chování, které spec přímo neříká

- **Skip:** SC2, SC3 a SC6 potřebují Service (SC1). SC4 potřebuje monitor ze SC3, SC5 monitor se správným portem ze SC4,
  SC7 a SC8 target ze SC6. Ostatní kontroly běží i po `fail` (např. S10: SC2 `fail`, SC3–SC5 `pass`, SC6 `fail`).
- **SC3:** ServiceMonitory a PodMonitory se čtou ze všech namespace a filtrují podle `namespaceSelector`
  (bez něj = vlastní namespace monitoru). Zpráva rozliší „Žádný ServiceMonitor ani PodMonitor…“ (S01)
  a „…selector neodpovídá…“ (S02). Anotace `prometheus.io/scrape: "true"` bez monitoru = `warn`.
- **SC5:** sémantika prometheus-operatoru: `serviceMonitorSelector` nil = nic, `{}` = vše;
  `*NamespaceSelector` nil = jen namespace Promethea, `{}` = všechny.
- **SC6:** target se páruje podle labelů `namespace` a `service` (u PodMonitoru `pod`). Evidence ukazuje i počet
  zahozených (dropped) targetů Service, např. S03 a S06 (port, který monitor nevybral).
- **SC7:** všechny targety down = `fail` s `lastError`. Jen část down = `warn`. `health: unknown` = `warn`.
- **SC8 (liší se od spec 30):** dotaz `max(max_over_time(scrape_samples_scraped{namespace,service}[10m]))`.
  Dotaz ze spec 30 `{namespace,service}` vrací falešné série z kube-state-metrics (S01 dával 3 série) a Prometheus
  ho kvůli ceně odmítal (viz `scenarios/fixtures/README.md`). `scrape_samples_scraped` zapisuje Prometheus jen pro
  skutečný scrape. Spec 30 zatím uvádí původní dotaz.
- **Chyba API** (Prometheus nedostupný, 403…): dotčená kontrola `error` (`confidence: low`), běh pokračuje.
- Jména `namespace` a `service` musí být jména objektů Kubernetes (DNS-1123), jinak chyba (MCP vrátí `{"error": ...}`).

## Fixtures a baseline (srovnání bez agenta)

`--fixtures DIR` čte snímek `scenarios/fixtures` (Jakub, 29. 11.) místo clusteru. Snímek nemá
`scrape_samples_scraped`; fixture Prometheus ho odvozuje z targetů (up → vzorky jsou, down → 0, bez targetu → nic).

`scrape-check baseline` spustí porovnávač na fixtures sady `test` (S03, S04, S06, S08) a pravidly
„první fail → `root_cause`“ určí příčinu (`src/scrape_check/baseline.py`). Výstup `docs/results/baseline.csv`
ve sloupcích `docs/results/measurement.csv`, `model = baseline-rules`, tokeny a cena prázdné.
Výsledek: 3/4 správně. S08 (Kyverno) pravidla nepoznají: „context deadline exceeded“ odhadnou jako
`scrape_timeout` s `confidence: low`.

## RBAC

| apiGroup | resource | verbs |
|---|---|---|
| `""` | `services`, `pods`, `namespaces` | `get`, `list` |
| `discovery.k8s.io` | `endpointslices` | `get`, `list` |
| `monitoring.coreos.com` | `servicemonitors`, `podmonitors`, `prometheuses` | `get`, `list` |

Žádné `secrets`. Odpovídá `components.scrapeCheck.clusterRules` v `deploy/chart/values.yaml`.
Síť: scrape-check → Prometheus (`PROMETHEUS_URL`) a Kubernetes API.
