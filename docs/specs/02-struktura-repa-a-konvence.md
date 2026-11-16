# 02 – Struktura repa a konvence

## Struktura

```
apps/
  cert-check/        Anna    (spec 20)
  scrape-check/      Jana    (spec 30)
  hubble-mcp/        Adam    (spec 41)
  web/               ?       (spec 50)  backend/ (FastAPI), frontend/ (React)
agent/               Adam    Kagent YAML: ModelConfig, Agent, RemoteMCPServer (spec 40)
deploy/
  chart/             Jakub   Helm chart cluster-radar (všechny aplikace)
argocd/              Jakub   Application manifesty
scenarios/           Jana    Scénáře poruch (spec 31)
hack/kind/           Jakub   Lokální prostředí (spec 11)
docs/specs/                  Specy
docs/results/                Výsledky měření
```

## Konvence

| Věc | Pravidlo |
|---|---|
| Jazyk aplikací | Python 3.12. Web: backend Python (FastAPI), frontend React. |
| MCP servery | Knihovna FastMCP, transport streamable HTTP |
| Konfigurace | Jen proměnné prostředí. Výchozí hodnoty v README aplikace. |
| Port | 8080 |
| Namespace v clusteru | `cluster-radar` (aplikace), `kagent` (agent), `scn-NN` (scénáře) |
| Image | `registry.gitlab.com/<skupina>/cluster-radar/<aplikace>:<git-sha>` |
| Logy aplikací | stdout, 1 řádek = 1 JSON objekt |
| Testy | `apps/<aplikace>/tests/`. Spuštění jedním příkazem z README. |

## Každá aplikace obsahuje

1. `Dockerfile`
2. `README.md`: jak spustit lokálně na kind, proměnné prostředí, příklad výstupu.
3. Testy podle spec.
4. RBAC požadavky (seznam resource + verb) v README. Jakub je přepíše do chartu.
