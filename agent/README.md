# agent/ – Kagent agent scrape-investigator

Spec: `docs/specs/40-agent.md`. Agent jen čte, v clusteru nic nemění.

## Verze Kagentu: v1.0.x

Rozhodnutí (Jakub, 22. 11.): **Kagent v1**. API `api.kagent.dev/v1alpha3`. Staré `kagent.dev/v1alpha2` (v0.10.x) v1 neobsluhuje
a nepřevádí, upgrade z 0.x na místě nejde.

| Soubor | Obsah |
|---|---|
| `modelconfig.yaml` | ModelConfig `haiku` (`claude-haiku-5-5`), `sonnet` (`claude-sonnet-5-5`), Secret `kagent-anthropic` |
| `kagent-tools-ro.yaml` | Vlastní instance kagent-tools jen pro čtení (SA, ClusterRole, Deployment, Service, RemoteMCPServer) |
| `mcp-servers.yaml` | RemoteMCPServer `scrape-check`, `hubble-mcp` (ns `cluster-radar`, port 8080, `/mcp`) |
| `agent.yaml` | Harness + AgentTemplate (prompt, model, whitelist nástrojů) + Agent `scrape-investigator` |
| `TOOLS.md` | Povolené a zakázané nástroje, checklist ověření |

Co se oproti v0.10 změnilo:
- Agent se dělí na **AgentTemplate** (`systemPrompt`, `modelConfig.name`, `tools`), **Harness** (runtime) a **Agent** (spojí je).
- Nástroje: `tools[].mcp.server{kind,name}` + `tools[].mcp.tools` (dřív `type: McpServer`, `toolNames`, `apiGroup`).
- A2A je vždy zapnuté, `a2aConfig` zmizelo.

### Požadavky v1 na platformu (infra repo, spec 10/11)

Kagent v1 spouští každého agenta na **Agent Substrate** (sandbox gVisor). Podle dokumentace v1.0:
- Kubernetes **1.37+** (stránka verzí uvádí testy v CI na 1.35, ověřit na Talosu i kind),
- PostgreSQL 15+ (vlastní, 4 Secrety s connection stringy), objektové úložiště (výchozí RustFS),
- Helm charty v pořadí: `kagent-crds`, `substrate-crds`, `substrate-podcert`, `substrate-atelet`, `substrate`, `kagent`
  (`oci://ghcr.io/kagent-dev/...`, verze 1.0.x),
- kagent values `substrateWorkerPool.create: true`, `controller.substrateClientCertificate.enabled: true`,
  label `ate.dev/api-access=true` na namespace `kagent`.
- Vestavěné kagent-tools omezit na čtení (obojí najednou, docs varují před jen jedním):
  `kagent-tools.tools.args: ["--read-only"]`, `kagent-tools.rbac.readOnly: true`.

Harness v `agent.yaml` odkazuje na worker pool `kagent-default` a snapshoty `s3://ate-snapshots/kagent/` (výchozí názvy z docs).
Pokud je infra pojmenuje jinak, uprav Harness.

## Nasazení

Přes ArgoCD: `argocd/apps/cluster-radar-agent.yaml` (wave 2, jen `agent/*.yaml`). Pořadí Harness -> AgentTemplate -> Agent drží
`argocd.argoproj.io/sync-wave` v `agent.yaml`. Ručně (kind):

```
kubectl -n kagent create secret generic kagent-anthropic --from-literal ANTHROPIC_API_KEY=...
kubectl apply -f agent/modelconfig.yaml -f agent/kagent-tools-ro.yaml -f agent/mcp-servers.yaml
kubectl apply -f agent/agent.yaml
kubectl -n kagent get agent,agenttemplate,harness,remotemcpserver,modelconfig
```

## Dotaz na agenta

CLI v1 (session):

```
kubectl -n kagent port-forward svc/kagent-controller 8083:8083
SESSION_ID=$(kagent agent session create --agent scrape-investigator -o json | jq -r '.session.id')
kagent agent invoke --session "$SESSION_ID" --task "Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?"
```

A2A (pro web backend, spec 50): JSON-RPC `POST http://kagent-controller.kagent.svc:8083/agents/kagent/scrape-investigator`,
hlavička **`A2A-Version: 1.0`** (bez ní controller požadavek odmítne). Agent card:
`GET .../agents/kagent/scrape-investigator/.well-known/agent-card.json`. Stará cesta `/api/a2a/...` ve v1 není.

## Haiku / Sonnet

Výchozí je `haiku` (ladění na sadě `dev`). Sonnet jen pro měření (spec 31) a demo:

```
kubectl -n kagent patch agenttemplate scrape-investigator --type merge -p '{"spec":{"modelConfig":{"name":"sonnet"}}}'
```

V clusteru s ArgoCD (selfHeal) to ArgoCD vrátí: změň `modelConfig.name` v `agent.yaml` v Gitu.

## Rozpočet (limit klíče 100 USD)

- Ladění jen Haiku. Sonnet: sada `test` 4 scénáře × 3 běhy + sada `dev` 7 × 1 (DoD spec 40) + demo = min. 19 běhů.
- Po prvním změřeném běhu: cena běhu × 19 + rezerva, porovnat s limitem. Návrh: spend limit 100 USD, upozornění 70 USD.
- Tokeny ve výsledku A2A tasku: `metadata["https://kagent.dev/extensions/usage/v1"]`
  (`inputTokens`, `outputTokens`, `totalTokens`, `models[]`), jen u harnessu `kagent`. Per událost: `kagent.dev/a2a/usage`.
  Zdroj pravdy pro útratu: Anthropic Console.
- Limit 20 volání nástrojů je jen v system promptu (CRD ho nevynucuje).

## RBAC

- `kagent-tools-ro`: vlastní SA, ClusterRole jen get/list/watch, vyjmenované zdroje, **bez `secrets` a bez `pods/exec`**,
  příznak `--read-only`, jen balíky `k8s,prometheus`.
- Cilium nástroje potřebují `pods/exec`, proto vypnuté.

## Neověřeno (nic neběželo na clusteru s Kagent v1)

- Instalace v1 + Substrate na kind a Talosu (verze Kubernetes 1.37+, PostgreSQL, úložiště)
- Názvy `kagent-default` (worker pool), `s3://ate-snapshots/kagent/`, digest image `golang-adk` z docs
- Že image `ghcr.io/kagent-dev/kagent/tools:0.3.0` existuje s tímto tagem (chart nechává tag prázdný)
- Názvy Service `kagent-controller`, `kps-prometheus` (monitoring)
- Existence modelů `claude-haiku-5-5`, `claude-sonnet-5-5` v Anthropic API
- Chování při nejasném namespace (otázka + JSON s `unknown`/`low`, prázdné `service`) vůči schématu spec 01
