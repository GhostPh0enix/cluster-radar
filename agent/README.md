# agent/ – Kagent agenti scrape-investigator a radar

Spec: `docs/specs/40-agent.md` (scrape-investigator), `docs/specs/42-agent-radar.md` (radar). Oba agenti jen čtou, v clusteru nic nemění.

## Agent radar (spec 42)

Obecný asistent pro chat na webu (spec 51): metriky, certifikáty, řízená porucha i obecné dotazy („co znamená
ResolvedRefs=False“). Soubor `radar.yaml`. `scrape-investigator` (`agent.yaml`) zůstává beze změny, na něm běží
měření (spec 31) a tlačítko „Proč?“.

- A2A: `http://kagent-controller.kagent.svc:8083/api/a2a/kagent/radar` (web: `KAGENT_RADAR_A2A_URL`).
- Model: `haiku` (ladění), pro demo `sonnet` (patch jako níže, jen s `agent radar`).
- Nástroje (jen čtení):

| Server (RemoteMCPServer) | Nástroje |
|---|---|
| `kagent-tools-ro` | `k8s_get_resources`, `k8s_describe_resource`, `k8s_get_resource_yaml`, `k8s_get_pod_logs`, `k8s_get_events`, `prometheus_query_tool` |
| `scrape-check` | `scrape_check` |
| `hubble-mcp` | `hubble_flows`, `hubble_drops` |
| `cert-check` (spec 21) | `cert_list_targets`, `cert_check_host`, `cert_check_cluster` |

- Vstup: jedna zpráva A2A s blokem `[kontext]` (stránka, volitelně `data` max 4 KB) a `[dotaz]`. Navazující dotaz
  jde se stejným `contextId`.
- Výstup: 2–6 vět česky + poslední blok ```json s `topic`, `subject`, `root_cause` (podle tématu, u `general` `null`),
  `confidence`, `summary`, `steps`, `evidence`, `recommendation`.
- Kvůli certifikátům má `kagent-tools-ro` navíc čtení Ingress, Gateway API (`gateways`, `httproutes`,
  `referencegrants`) a cert-manager (`certificates`, `certificaterequests`, `issuers`, `clusterissuers`, `orders`,
  `challenges`). Secrety dál ne.
- **Návrhy testů (spec 61):** na dotaz „otestuj, jestli si všimneme, když…“ / „co když vypadne…“ agent navrhne
  scénář řízené poruchy, nic nespouští. Najde namespace s labelem `cluster-radar/chaos=allowed`, jejich Service,
  u výpadku nodu workery (bez control-plane) a PrometheusRule, které poruchu pokryjí. Druh: `PodChaos` (služba
  spadne), `NodeFailure` (node `auto` nebo jmenovaný worker), `StressChaos` (CPU, paměť), `NetworkPolicy` (odříznutá
  síť). Výstup: `topic: chaos`, `root_cause: "chaos_proposal"` a navíc pole `chaos_proposal` = scénář v2 bez `id`,
  `source: agent`. Když žádné pravidlo poruchu nepokryje, `expected_result: fail` (slepé místo). Tvrdá pravidla
  v promptu: jen namespace s labelem, nikdy control-plane, max 5 služeb a 5 min. Skutečná pojistka je validace
  v chaos-check (`POST /api/v1/validate`), web před spuštěním vždy validuje a chce potvrzení. Kvůli tomu má
  `kagent-tools-ro` navíc čtení `nodes` (get/list/watch). Výsledek proběhlého testu agent vysvětluje jako dřív
  (`alert_ok`, `alert_missing_rule`, `alert_threshold`).
- **Pozor:** nedostupný MCP server shodí celý běh agenta („failed to init MCP session“). `cert-check` s endpointem
  `/mcp` (spec 21) musí být nasazený dřív než `radar`. Do té doby `radar` neodpoví, `scrape-investigator` funguje dál
  (cert-check nepoužívá).
- Nasazení: ArgoCD aplikace `cluster-radar-agent` bere všechny `agent/*.yaml`, `radar.yaml` se nasadí sám.
- Akceptační dotazy: `scenarios/radar-questions.yaml`, výsledky `docs/results/radar-agent.md`.

Ruční dotaz bez port-forwardu (přes service proxy API serveru, jako `scenarios/measure.py`):

```
kubectl create --raw /api/v1/namespaces/kagent/services/kagent-controller:8083/proxy/api/a2a/kagent/radar/ -f q.json
```

## Stav ověření

Nic zde nebylo spuštěno na clusteru (kind/kubectl nebyly k dispozici). Seznam neověřeného viz dole.

## Předpoklady

- kind cluster z `hack/kind/up.sh --with-kagent` (Cilium, Hubble, kps, Kyverno, Kagent)
- `export ANTHROPIC_API_KEY=...` před `up.sh`. Skript z něj vytvoří Secret `kagent-anthropic` (klíč `ANTHROPIC_API_KEY`). Klíč nikdy do Gitu.
- Běžící `scrape-check` a `hubble-mcp` v namespace `cluster-radar`
- CRD verze: tyto soubory používají `kagent.dev/v1alpha2` (Kagent v0.10.x). Kagent v1.0.x má jen `api.kagent.dev/v1alpha3`, jiný tvar Agenta a vyžaduje Substrate. Rozhodnutí 22. 11.: Kagent v0.10.x. Na kind neověřeno.

## Nasazení (pořadí)

```
hack/kind/up.sh --with-kagent
kubectl apply -f agent/modelconfig.yaml
kubectl apply -f agent/kagent-tools-ro.yaml
kubectl apply -f agent/mcp-servers.yaml
kubectl apply -f agent/agent.yaml
kubectl apply -f agent/radar.yaml   # až běží cert-check s /mcp
kubectl -n kagent get agent,remotemcpserver,modelconfig
```

Před použitím projdi checklist v `TOOLS.md`.

## Dotaz na agenta

CLI (v0.10.x, controller přes port-forward; název Service ověřit):

```
kubectl -n kagent port-forward svc/kagent-controller 8083:8083
kagent invoke --agent scrape-investigator --task "Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?"
```

UI: `kubectl -n kagent port-forward svc/kagent-ui 8080:8080`, vybrat agenta `scrape-investigator` (název Service ověřit).

A2A: `http://kagent-controller.kagent.svc:8083/api/a2a/kagent/scrape-investigator`.

Pro v1.0.x je flow jiný: `kagent agent session create --agent ...` a `kagent agent session invoke --session <id> --task ...`.

## Haiku / Sonnet

Výchozí je `haiku` (ladění na sadě `dev`). Sonnet jen pro měření (spec 31) a demo.

```
kubectl -n kagent patch agent scrape-investigator --type merge -p '{"spec":{"declarative":{"modelConfig":"sonnet"}}}'
```

Zpět: stejně s `"haiku"`. Nebo změň `modelConfig` v `agent.yaml` a `kubectl apply`. Po přepnutí zkontroluj, že pod agenta restartoval.

## Rozpočet (limit klíče 100 USD)

- Ladění jen Haiku. Sonnet jen pro měření a DoD spec 40:
  - sada `test` (S03, S04, S06, S08) × 3 běhy = 12 běhů Sonnet
  - sada `dev` (S00, S01, S02, S05, S07, S09, S10) × 1 běh = 7 běhů Sonnet (DoD: správná `root_cause` min. 6 ze 7)
  - demo
  - celkem min. 19 běhů Sonnet + demo
- Odhad nákladů: tokeny na běh zatím neznámé (nic nebylo spuštěno). Po prvním změřeném běhu: cena běhu × 19 + rezerva na opakování, součet porovnat s limitem 100 USD a teprve pak potvrdit práh 70 USD.
- Navržené pravidlo (ke schválení): v Anthropic Console nastavit spend limit 100 USD a upozornění na 70 USD. Po 70 USD žádný Sonnet mimo měření.
- U každého běhu zapsat: model, input_tokens, output_tokens, tool_calls, duration_s, cost_usd (sloupce `measurement.csv`, spec 31).
- Kde číst tokeny:
  - výsledek A2A tasku: `metadata["kagent_usage_metadata"]` (`promptTokenCount`, `candidatesTokenCount`, `totalTokenCount`), neověřeno na živém payloadu
  - UI Kagentu: události session
  - Anthropic Console: skutečná útrata (zdroj pravdy pro rozpočet)
- Cenu počítej z aktuálního ceníku Anthropic pro `claude-haiku-5-5` a `claude-sonnet-5-5`. Ceny zde neuvádím, nejsou ověřené.
- Agent nemá v CRD limit volání nástrojů ani iterací. Limit 20 volání je jen v system promptu (neprosaditelný tvrdě).

## RBAC kagent-tools (zjištění)

- Výchozí chart: ClusterRole `<fullname>-cluster-admin-role` s `*` na `*` (vč. secrets), vazba `<fullname>-cluster-admin-rolebinding`. ServiceAccount `kagent-tools` (release `kagent`). Z research, neověřeno na clusteru.
- Proto agent používá druhou instanci `kagent-tools-ro` (`kagent-tools-ro.yaml`): vlastní SA, ClusterRole get/list/watch s vyjmenovanými zdroji bez `secrets` a bez `pods/exec`, jen balíky `k8s,prometheus`. Bez příznaku `--read-only`: ten v kagent-tools 0.2.1/0.3.1 odebere všechny `k8s_*` nástroje (ověřeno 22. 11.). Zápis blokuje RBAC + whitelist.
- Alternativa: Helm `rbac.readOnly=true` + `tools.args={--read-only}`. Read role nemá CRD (monitory, Cilium, Kyverno) a nodes, bylo by nutné `rbac.additionalRules`.
- Vestavěná instance zůstává s cluster-admin pro ostatní vestavěné agenty. Doporučení Jakubovi: v `hack/kind/values/` nasadit `rbac.readOnly=true`, nebo vestavěné agenty vypnout.
- Cilium nástroje: potřebují `pods/exec` (zápisové oprávnění), proto vypnuté.

## Neověřeno

- Že se Kagent v0.10.x na kind/cloud instaluje a CRD odpovídají v1alpha2
- Pole CRD v1alpha2 jsou z GitHub zdrojů v0.10.6, ne z živého CRD
- Existence modelů `claude-haiku-5-5`, `claude-sonnet-5-5` (podle spec) v Anthropic API
- Image `ghcr.io/kagent-dev/kagent/tools:0.2.1` (verze z Kagent 0.10.0 na clusteru), příznaky `--tools`, `--port` ověřeny lokálně (`--help`, `tools/list`)
- Názvy Service: `scrape-check`, `hubble-mcp` (cluster-radar), `kps-kube-prometheus-stack-prometheus` (monitoring, ověřeno na clusteru 22. 11.), `kagent-controller`, `kagent-ui`
- Namespace `cluster-radar`: chová se cross-namespace RemoteMCPServer bez `allowedNamespaces` (server je v `kagent`, cíl jen URL, mělo by být bez omezení)
- Že `k8s_*` nástroje bez `kubectl` oprávnění na `secrets` selžou čitelnou chybou (agent musí zvládnout)
- Tvar tokenů ve výsledku A2A
- Chování při dotazu s nejasným namespace: agent vrátí otázku + JSON s `unknown`/`low` a prázdnými poli (splňuje DoD "každá odpověď obsahuje JSON"). Platnost proti schématu spec 01 (prázdné `service`) neověřena
