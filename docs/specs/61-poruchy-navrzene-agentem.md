# 61 – Poruchy navržené agentem a výpadek nodu

**Osoby:** Jakub (chaos-check, web), Adam (agent), Jana (demo prostředí) · rozšíření spec 60

**Cíl:** Uživatel napíše „otestuj, jestli si všimneme, když spadne storefront“ nebo „co když vypadne jeden worker se
službami orders“. Agent `radar` navrhne test (scénář), web ho ukáže, člověk ho uloží nebo spustí, chaos-check ho
provede a vyhodnotí alert. Uložený test jde opakovat. Agent sám nic nespouští (jen čtení).

## Scénář (schéma v2)

```yaml
id: D1                       # builtin: K*, D*; uložený uživatelem: U-<8 znaků>
title: Výpadek storefront
description: …
kind: PodChaos | StressChaos | NetworkPolicy | NodeFailure
duration: 2m                 # 30s–5m
target:
  namespace: shop            # musí mít label cluster-radar/chaos=allowed (výjimka: CHAOS_NAMESPACE kvůli K1–K4)
  services: [storefront]     # 1–5 Service; pody = Service.spec.selector
  node: null                 # jen NodeFailure: jméno workeru nebo "auto" (worker s nejvíc pody cílových služeb)
spec: {action: pod-failure}  # podle kind, jako spec 60; NodeFailure spec nemá
expected_alert: PrazirnaServiceDown
expected_alert_labels: {namespace: shop, service: storefront}   # volitelné, filtr aktivního alertu
alert_timeout_s: 180
recovery_timeout_s: 300
expected_result: pass | fail # fail = čekáme slepé místo
source: builtin | user | agent
```

Starý tvar bez `target` (K1–K4 v `scn-chaos`) = `target: {namespace: CHAOS_NAMESPACE, services: [CHAOS_SERVICE]}`.

## Bezpečnost (validace v chaos-check, ne v agentovi)

- Namespace jen s labelem `cluster-radar/chaos=allowed` (+ `CHAOS_NAMESPACE`). Nikdy `kube-system`, `monitoring`,
  `cluster-radar`, `kagent`, `argocd` ani jiný bez labelu.
- `duration` ≤ 5 min, nejvýš 5 služeb a 20 podů, jeden běh naráz (jako dnes).
- **NodeFailure** (simulovaný výpadek nodu):
  1. jen worker (node bez labelu `node-role.kubernetes.io/control-plane`), Ready, a po vyřazení zůstanou ≥ 2
     schedulable workery,
  2. `cordon` (spec.unschedulable=true) + anotace `cluster-radar/cordoned-by=<run_id>`,
  3. PodChaos `pod-failure` se selektorem `nodes: [<node>]` a `namespaces` = všechny povolené namespace (výpadek
     postihne všechno, co na nodu z povolených namespace běží, nic jiného),
  4. po `duration` smazat PodChaos a `uncordon` (jen node s naší anotací). Úklid i při chybě (`finally`) a při
     startu chaos-check (node s anotací bez aktivního běhu → uncordon).
  Skutečné vypnutí VM ne (Chaos Mesh to na Talosu/OpenStacku neumí, viz plán R5).
- RBAC chaos-check: ClusterRole na Chaos Mesh objekty a `networkpolicies` (create/delete/get/list, patch kvůli
  finalizeru), `nodes` get/list/patch, `services`/`pods`/`namespaces` get/list, `configmaps` get/list. Vytváří jen
  v povolených namespace (hlídá kód, RBAC to neumí omezit labelem).

## chaos-check API (rozšíření)

- `GET /api/v1/scenarios`: builtin scénáře z ConfigMap `CHAOS_NAMESPACE/chaos-scenarios` **a** ze všech ConfigMap
  s labelem `cluster-radar/chaos-scenarios=true` v povolených namespace.
- `POST /api/v1/validate` `{"scenario": {...}}` → `200 {"scenario": <normalizovaný>, "warnings": [...], "plan": {...}}`
  nebo `422 {"errors": [...]}`. `plan` = co se stane: namespace, služby, počet podů, node (u `auto` vybraný),
  jestli pravidlo `expected_alert` existuje. Chybějící pravidlo je jen warning (může to být hledané slepé místo).
- `POST /api/v1/run` přijme `{"scenario": "K1"}` (jako dnes) nebo `{"scenario": {...}}` (inline, projde validací).
- `GET /api/v1/nodes` → workery `[{"name", "ready", "schedulable", "pods_in_allowed": N}]` (pro web a `auto`).
- Monitoring: `target_up` pro všechny cílové služby (`up{namespace, service}`; žádná série = down), `alert_firing`
  s filtrem `expected_alert_labels`.

## Agent `radar` (téma chaos)

Na dotaz typu „otestuj / co když vypadne …“ najde (jen čtení): povolené namespace (`k8s_get_resources namespaces`
s label selectorem), služby, workery, PrometheusRule pokrývající služby. Výstup jako spec 42, `topic: chaos`,
`root_cause: "chaos_proposal"` a navíc pole `chaos_proposal` = scénář výše bez `id` (`source: agent`). Pokud
žádné pravidlo poruchu nepokryje, `expected_result: fail` a v textu to řekne (budeme hledat slepé místo).
Nikdy nenavrhne namespace bez labelu ani control-plane node. Na výsledek proběhlého testu odpovídá jako dnes
(`alert_ok`, `alert_missing_rule`, `alert_threshold`).

## Web

Stránka Porucha:
- Seznam testů: builtin + uložené (`U-…`), u každého poslední výsledek a Spustit.
- **Nový test**: pole „Co chcete otestovat?“ → chat s agentem `radar` (stránka `porucha`) → karta návrhu (co, kde,
  jak dlouho, node, čekaný alert, čekaný výsledek, varování z `validate`) → **Uložit** / **Spustit** / Upravit
  (JSON v rozbalovacím editoru). Před spuštěním vždy `validate` a potvrzení.
- Tabulka `chaos_scenarios` v DB webu (uložené testy). Běhy jako dnes.
- Demo režim: návrh podle klíčových slov („storefront“, „worker/node“, „CPU“) a zrychlený běh.

## Demo prostředí (doplnění spec 32)

- Namespace `orders` se zdravými službami `orders-api` a `order-worker` (podinfo, ServiceMonitor v pořádku).
- Label `cluster-radar/chaos=allowed` na `shop` a `orders`.
- PrometheusRule `prazirna-alerts` (label `release: kps`): `PrazirnaServiceDown` s labely `namespace`, `service`:
  deployment bez dostupných replik (`kube_deployment_status_replicas_available == 0`, `label_replace` deployment →
  service) nebo `up == 0`, `for: 30s`, namespace `shop|orders`. Záměrně žádné pravidlo na CPU (slepé místo).
- ConfigMap `shop/prazirna-chaos-scenarios` (label `cluster-radar/chaos-scenarios=true`): D1 výpadek storefront
  (PodChaos 2m, pass), D2 výpadek workeru se službami orders (NodeFailure auto, 3m, pass), D3 CPU orders-api
  (StressChaos 3m, `PrazirnaCpuSaturated`, fail = slepé místo).

## Hotovo, když

- Testy chaos-check: validace (každé pravidlo z Bezpečnosti), NodeFailure včetně úklidu po chybě a po restartu.
- V clusteru projde D1 (alert do 3 min) a D2 (node se po testu uncordonuje, služby se obnoví), D3 ukáže slepé místo.
- Dotaz „Otestuj, jestli si všimneme, když spadne storefront“ → návrh ekvivalentní D1, projde `validate`.
