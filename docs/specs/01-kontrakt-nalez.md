# 01 – Kontrakt: nález, běh, diagnóza

Platí pro všechny aplikace. Změna jen přes MR. Schvaluje Jakub.

## Nález (finding)

Výstup modulu 1 a porovnávače z modulu 2.

```json
{
  "module": "cert-check",
  "check": "tls_match",
  "status": "fail",
  "confidence": "high",
  "target": {"kind": "Gateway", "namespace": "web", "name": "public", "host": "app.example.cz"},
  "message": "Služba vrací jiný certifikát, než je v Secretu.",
  "evidence": [
    {"source": "tls", "query": "handshake 203.0.113.10:443 SNI=app.example.cz", "result": "sha256=AB12…"},
    {"source": "k8s", "query": "secret web/app-tls tls.crt", "result": "sha256=CD34…"}
  ]
}
```

| Pole | Hodnoty | Pravidlo |
|---|---|---|
| `module` | `cert-check`, `scrape-check` | |
| `check` | ID kontroly ze spec modulu | |
| `status` | `pass`, `warn`, `fail`, `error`, `skip` | `error` = kontrola nešla provést. `skip` = nespuštěno, protože selhala předchozí kontrola. |
| `confidence` | `high`, `medium`, `low` | Viz níže. |
| `target` | `kind`, `namespace`, `name`, `host` | `host` jen modul 1. |
| `message` | 1 věta česky | |
| `evidence[]` | `source`, `query`, `result` | `source`: `k8s`, `prometheus`, `hubble`, `tls`, `http`, `dns`, `kyverno`. `result` max. 2000 znaků. |

**Míra jistoty:**
- `high`: přímý důkaz. Příklad: otisk nesouhlasí, target je down s chybou, Hubble ukazuje DROPPED.
- `medium`: nepřímý důkaz. Příklad: politika pravděpodobně blokuje provoz.
- `low`: závěr bez ověření.

## Běh (run)

Odpověď na `POST /api/v1/run` a výstup CLI.

```json
{
  "run_id": "uuid4",
  "module": "cert-check",
  "started_at": "2026-11-20T10:00:00Z",
  "finished_at": "2026-11-20T10:00:04Z",
  "summary": {"pass": 3, "warn": 1, "fail": 1, "error": 0, "skip": 0},
  "findings": [],
  "targets": [
    {"target": {"kind": "Gateway", "namespace": "web", "name": "public", "host": "app.example.cz"},
     "status": "fail", "message": "3/5 prošlo. Pozor: tls_match, http_reachable."}
  ]
}
```

**`targets[]`** (NÁVRH, čeká na schválení Jakubem; volitelné, zatím jen `cert-check`): souhrn za každý cíl.
`status` = nejhorší status nálezů cíle (pořadí `error` > `fail` > `warn` > `pass` > `skip`), `message` podle spec 20.
Důvod: spec 20 definuje „výsledek cíle“ a jeho `message`, ale kontrakt pro ně neměl pole, takže je cert-check dával jen do logu.
Web (spec 50) by jinak musel stav cíle dopočítávat sám.

## Diagnóza (diagnosis)

Výstup agenta. Agent ji vrátí jako poslední blok ```json v odpovědi.

```json
{
  "service": {"namespace": "scn-07", "name": "podinfo"},
  "root_cause": "network_policy_drop",
  "confidence": "high",
  "summary": "NetworkPolicy deny-monitoring zahazuje provoz z Promethea na port 9898.",
  "steps": [
    {"n": 1, "tool": "scrape_check", "observation": "SC7 fail: context deadline exceeded"},
    {"n": 2, "tool": "hubble_flows", "observation": "12× DROPPED, POLICY_DENIED"}
  ],
  "evidence": [{"source": "hubble", "query": "monitoring/prometheus-kps-prometheus-0 → scn-07:9898", "result": "DROPPED ×12"}],
  "recommendation": "Povolit ingress z namespace monitoring na port 9898."
}
```

**`root_cause`** – povolené hodnoty:

| Hodnota | Význam |
|---|---|
| `service_not_found` | Service neexistuje |
| `no_endpoints` | Service nemá žádný ready endpoint |
| `no_scrape_config` | Žádný ServiceMonitor ani PodMonitor |
| `monitor_selector_mismatch` | Selector monitoru neodpovídá labelům Service |
| `monitor_port_mismatch` | Port v monitoru neexistuje v Service |
| `monitor_not_selected_by_prometheus` | Prometheus monitor nevybírá (chybí label `release: kps`) |
| `wrong_metrics_path` | Špatná cesta, aplikace vrací 404 |
| `app_not_exposing_metrics` | Na portu nic neposlouchá |
| `network_policy_drop` | NetworkPolicy nebo CiliumNetworkPolicy zahazuje provoz |
| `kyverno_policy` | Příčinu vytvořila politika Kyverno |
| `scrape_timeout` | Aplikace odpovídá pomaleji než `scrapeTimeout` |
| `no_problem` | Metriky chodí |
| `unknown` | Příčinu nelze určit |

## HTTP rozhraní aplikací

| Aplikace | Endpointy | Port |
|---|---|---|
| cert-check | `POST /api/v1/run`, `GET /healthz`, `GET /metrics` | 8080 |
| scrape-check | MCP (streamable HTTP) `/mcp`, `GET /healthz` | 8080 |
| hubble-mcp | MCP (streamable HTTP) `/mcp`, `GET /healthz` | 8080 |
| web | viz spec 50 | 8080 |
