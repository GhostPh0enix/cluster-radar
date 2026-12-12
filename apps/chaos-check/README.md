# chaos-check

Modul 3 Cluster Radaru: řízená porucha a ověření alertu. Spec: `docs/specs/60-rizena-porucha.md`,
rozšíření o scénáře navržené agentem a výpadek nodu `docs/specs/61-poruchy-navrzene-agentem.md`.

Vyvolá výpadek služeb přes Chaos Mesh (nebo NetworkPolicy, nebo simulovaný výpadek workeru) a ověří, že přišel
očekávaný alert, že se služby obnovily a že alert zmizel. Když alert nepřijde, je to nález: slepé místo v alertingu.

## Scénář (schéma v2, spec 61)

```yaml
id: D1                        # builtin K*, D*; uložený U-<8 znaků>; inline běh bez id = "inline"
title: Výpadek storefront
kind: PodChaos                # PodChaos | StressChaos | NetworkPolicy | NodeFailure
duration: 2m                  # 30s–5m
target:
  namespace: shop             # label cluster-radar/chaos=allowed (nebo CHAOS_NAMESPACE)
  services: [storefront]      # 1–5 Service, pody = Service.spec.selector, celkem nejvýš 20 podů
  node: null                  # jen NodeFailure: jméno workeru nebo auto
spec: {action: pod-failure}   # spec Chaos Mesh objektu / NetworkPolicy; selector, duration, podSelector doplní chaos-check
expected_alert: PrazirnaServiceDown
expected_alert_labels: {namespace: shop, service: storefront}   # volitelné, filtr aktivního alertu
alert_timeout_s: 180          # 1–900
recovery_timeout_s: 300       # 1–900
expected_result: pass         # fail = čekáme slepé místo
source: builtin               # builtin | user | agent
```

Starý tvar bez `target` (K1–K4) = `target: {namespace: CHAOS_NAMESPACE, services: [CHAOS_SERVICE]}`.

## Bezpečnost (validace v kódu, `scenario.py`)

- Namespace jen s labelem `cluster-radar/chaos=allowed` nebo `CHAOS_NAMESPACE`. Nikdy `kube-*`, `monitoring`,
  `cluster-radar`, `kagent`, `argocd`, `chaos-mesh` (ani s labelem).
- `duration` 30 s–5 min, 1–5 služeb, které existují a mají selector, nejvýš 20 podů. Jeden běh naráz (jinak 409).
- **NodeFailure**: jen worker (bez labelu `node-role.kubernetes.io/control-plane`), Ready, ne cordon, a po vyřazení
  zůstanou ≥ 2 schedulable Ready workery. `auto` = takový worker s nejvíc pody cílových služeb. Před cordonem se
  stav nodu ověří znovu.
- Chybějící pravidlo alertu je jen varování (může jít o hledané slepé místo). Varování i pro namespace bez anotace
  `chaos-mesh.org/inject=enabled` (Chaos Mesh tam poruchu nevyvolá).

## Průběh běhu

1. **Předkontrola**: existuje pravidlo alertu (`/api/v1/rules`), všechny cílové služby jsou `up`
   (`up{namespace, service}`, žádná série = down), alert (s filtrem `expected_alert_labels`) nefiruje.
   Služba v nepořádku = porucha se nespustí.
2. **Porucha** v cílovém namespace:
   - `PodChaos` / `StressChaos`: jeden objekt na službu, selektor `namespaces: [ns]`, `labelSelectors` = Service.spec.selector,
   - `NetworkPolicy`: jedna na službu, `podSelector` = Service.spec.selector,
   - `NodeFailure`: cordon workeru + anotace `cluster-radar/cordoned-by=<run_id>`, pak `PodChaos` `pod-failure` se
     selektorem `nodes: [node]` a `namespaces` = všechny povolené namespace.

   Do 60 s ověří, že porucha opravdu působí (`AllInjected`). Když ne, běh skončí chybou a **nevyhodnocuje se jako slepé místo**.
3. **Alert**: Alertmanager `/api/v2/alerts` každých `POLL_S` sekund do `alert_timeout_s`.
4. **Konec poruchy**: po uplynutí trvání objekty smaže, node vrátí (uncordon, jen s anotací tohoto běhu).
5. **Obnova**: všechny služby `up` a alert pryč do `recovery_timeout_s`.
6. **Úklid**: objekty se smažou a node vrátí i při chybě (`finally`). Porucha, která se nikdy neprojevila, může zůstat
   viset na finalizeru Chaos Mesh: ten se odebere. U projevené poruchy nikdy (finalizer hlídá obnovu).
   Při startu chaos-check a před každým během se vrátí nody s anotací `cluster-radar/cordoned-by`, jejichž běh
   už neběží (pád nebo restart uprostřed NodeFailure).

Na Talosu nejde `NetworkChaos` ani `HTTPChaos` (Chaos Mesh potřebuje legacy iptables, Talos má nftables). Skutečné
vypnutí VM chaos-check nedělá.

Výstup: běh podle spec 01 (`module: chaos-check`), nálezy `alert_rule_present`, `preflight_healthy`, `chaos_injected`,
`alert_fired`, `service_recovered`, `alert_resolved` (target = cílový namespace a služby), časová osa (`timeline`),
`plan`, `result` a `matches_expectation` (výsledek odpovídá `expected_result` scénáře).

## API (port 8080)

| Endpoint | Co dělá |
|---|---|
| `GET /api/v1/scenarios` | Normalizované scénáře z `CHAOS_NAMESPACE/chaos-scenarios` a ze všech ConfigMap s labelem `cluster-radar/chaos-scenarios=true` v povolených namespace (vadný scénář se přeskočí, stejné id: první vyhrává) |
| `POST /api/v1/validate` `{"scenario": {...}}` | `200 {"scenario", "warnings", "plan"}` nebo `422 {"errors": [...]}` |
| `GET /api/v1/nodes` | Workery: `[{"name", "ready", "schedulable", "pods_in_allowed", "eligible", "cordoned_by"}]` |
| `POST /api/v1/run` `{"scenario": "K1"}` nebo `{"scenario": {...}}` | Validace, pak běh na pozadí: 202 + `run_id`. 404 neznámé id, 422 nevalidní (`errors`), 409 už běží jiný běh |
| `GET /api/v1/runs`, `GET /api/v1/runs/{id}` | Stav a výsledek (v paměti, posledních 50; trvalý záznam drží web) |
| `GET /healthz` | |

`plan` z validate:

```json
{"kind": "NodeFailure", "namespace": "orders",
 "services": [{"name": "orders-api", "selector": {"app": "orders-api"}, "pods": 2, "pods_on_node": 2}],
 "pods": 2, "node": "w2", "node_auto": true, "node_pods": 4, "namespaces": ["orders", "scn-chaos", "shop"],
 "duration_s": 180, "expected_alert": "PrazirnaServiceDown", "rule_exists": true}
```

`node_auto`, `node_pods` (pody z povolených namespace na nodu), `namespaces` a `pods_on_node` jen u NodeFailure.
`rule_exists` je `null`, když Prometheus nejde dotázat (pak varování).

## Proměnné prostředí

| Proměnná | Výchozí |
|---|---|
| `PROMETHEUS_URL` | `http://kps-kube-prometheus-stack-prometheus.monitoring:9090` |
| `ALERTMANAGER_URL` | `http://kps-kube-prometheus-stack-alertmanager.monitoring:9093` |
| `CHAOS_NAMESPACE` | `scn-chaos` |
| `SCENARIOS_CONFIGMAP` | `chaos-scenarios` |
| `CHAOS_SERVICE` | `podinfo` |
| `POLL_S` | `10` |

## RBAC

Jediný modul, který v clusteru něco mění. ClusterRole v chartu (`deploy/chart/values.yaml`,
`components.chaosCheck.clusterRules`): `podchaos`, `stresschaos` (get, list, create, delete, patch kvůli finalizeru),
`networkpolicies` (get, list, create, delete), `nodes` (get, list, patch), `services`, `pods`, `namespaces`,
`configmaps` (get, list). Že vytváří jen v povolených namespace, hlídá kód (RBAC neumí omezit labelem). Chaos Mesh má
navíc zapnutý filtr namespace (porucha jen v namespace s anotací `chaos-mesh.org/inject=enabled`).

Spouští ho jen člověk (web). Agent ho volat nesmí, jen navrhuje scénář.

## Vývoj

```bash
uv run pytest        # K1–K4, validace, NodeFailure, úklid, API s falešným časem, clusterem a monitoringem
```
