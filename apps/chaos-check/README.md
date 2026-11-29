# chaos-check

Modul 3 Cluster Radaru: řízená porucha a ověření alertu. Spec: `docs/specs/60-rizena-porucha.md`.

Vyvolá výpadek testovací služby přes Chaos Mesh a ověří, že přišel očekávaný alert, že se služba obnovila
a že alert zmizel. Když alert nepřijde, je to nález: slepé místo v alertingu.

## Průběh běhu

1. **Předkontrola**: existuje pravidlo alertu (`/api/v1/rules`), target je `up`, alert nefiruje. Služba v nepořádku = porucha se nespustí.
2. **Porucha**: vytvoří objekt Chaos Mesh (`PodChaos`, `StressChaos`, …) se selektorem `scn-chaos` / `app=podinfo`
   a trváním ze scénáře, nebo běžnou `NetworkPolicy`. Do 60 s ověří, že porucha opravdu působí (`AllInjected`).
   Když ne, běh skončí chybou a **nevyhodnocuje se jako slepé místo**.
3. **Alert**: Alertmanager `/api/v2/alerts` každých `POLL_S` sekund do `alert_timeout_s`.
4. **Konec poruchy**: po uplynutí trvání objekt smaže.
5. **Obnova**: target `up` a alert pryč do `recovery_timeout_s`.
6. **Úklid**: objekt se smaže i při chybě a počká se, až zmizí. Porucha, která se nikdy neprojevila, může zůstat
   viset na finalizeru Chaos Mesh: ten se odebere. U projevené poruchy nikdy (finalizer hlídá obnovu).

Na Talosu nejde `NetworkChaos` ani `HTTPChaos` (Chaos Mesh potřebuje legacy iptables, Talos má nftables).

Výstup: běh podle spec 01 (`module: chaos-check`), nálezy `alert_rule_present`, `preflight_healthy`, `chaos_injected`, `alert_fired`,
`service_recovered`, `alert_resolved`, časová osa (`timeline`), `result` a `matches_expectation` (výsledek odpovídá
`expected_result` scénáře).

## API (port 8080)

| Endpoint | Co dělá |
|---|---|
| `GET /api/v1/scenarios` | Scénáře z ConfigMapy `scn-chaos/chaos-scenarios` (`scenarios/K-chaos/scenarios.yaml`) |
| `POST /api/v1/run` `{"scenario": "K1"}` | Spustí běh na pozadí, 202 + `run_id`. Běží jen jeden (jinak 409). |
| `GET /api/v1/runs`, `GET /api/v1/runs/{id}` | Stav a výsledek (v paměti, posledních 50; trvalý záznam drží web) |
| `GET /healthz` | |

## Proměnné prostředí

| Proměnná | Výchozí |
|---|---|
| `PROMETHEUS_URL` | `http://kps-kube-prometheus-stack-prometheus.monitoring:9090` |
| `ALERTMANAGER_URL` | `http://kps-kube-prometheus-stack-alertmanager.monitoring:9093` |
| `CHAOS_NAMESPACE` | `scn-chaos` |
| `SCENARIOS_CONFIGMAP` | `chaos-scenarios` |
| `CHAOS_SERVICE` | `podinfo` |
| `POLL_S` | `10` |

## Bezpečnost

- Jediný modul, který v clusteru něco mění. Role (`scenarios/K-chaos/rbac.yaml`) jen v `scn-chaos`: `create`, `get`,
  `list`, `delete`, `patch` (finalizer) na objekty Chaos Mesh, `create`, `get`, `delete` na NetworkPolicy a `get` na
  ConfigMapu se scénáři. Chaos Mesh má zapnutý filtr namespace
  (porucha jde jen do namespace s anotací `chaos-mesh.org/inject=enabled`).
- Spouští ho jen člověk (web). Agent ho volat nesmí.

## Vývoj

```bash
uv run pytest        # běh K1–K4 s falešným časem, clusterem a monitoringem
```
