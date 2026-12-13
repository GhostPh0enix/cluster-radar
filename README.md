# Cluster Radar

Nástroj, který hledá **slepá místa** v provozu Kubernetes clusteru: problémy, které existující monitoring neukáže.
Například certifikát vyprší bez alertu nebo Prometheus nesbírá metriky ze služby a nikdo o tom neví.

Každý nález má důkaz, dotčenou službu a míru jistoty. AI agent podle nálezu hledá příčinu ve více zdrojích dat
a vysvětlí ji. V clusteru nic nemění.

Semestrální projekt předmětu ENC-AI (WS 2026/2027). Tým: Anna Gurina, Adam Žingor, Jana Tugusheva, Jakub Kaderka.
Zadání a motivace: [`proposal.md`](proposal.md).

## Moduly

| Modul | Co dělá | AI | Kód | Spec |
|---|---|---|---|---|
| **1 Kontrola certifikátů** | Pro každý TLS host z Ingress a Gateway API ověří Secret, platnost, DNS, že služba certifikát opravdu vrací, a HTTP. Metriky a alert na vypršení. | ne | [`apps/cert-check`](apps/cert-check) | [20](docs/specs/20-kontrola-certifikatu.md) |
| **2 Kontrola sběru metrik** | Porovnávač projde cestu sběru (Service → monitor → Prometheus → target → série). AI agent na otázku „proč nechodí metriky ze služby X“ najde příčinu. | ano | [`apps/scrape-check`](apps/scrape-check), [`agent/`](agent), [`apps/hubble-mcp`](apps/hubble-mcp) | [30](docs/specs/30-porovnavac-scrape.md), [40](docs/specs/40-agent.md), [41](docs/specs/41-hubble-mcp.md) |
| **3 Řízená porucha** | Vyvolá výpadek (Chaos Mesh) a ověří, že přišel očekávaný alert a služba se obnovila. Chybějící alert = slepé místo. | ne | [`apps/chaos-check`](apps/chaos-check), [`scenarios/K-chaos`](scenarios/K-chaos) | [60](docs/specs/60-rizena-porucha.md) |
| **Web** | Přehled, výsledky kontrol, dotaz na agenta, testovací scénáře, měření agenta | – | [`apps/web`](apps/web) | [50](docs/specs/50-web-ui-a-backend.md) |

Výstup všech modulů má jednotný formát nálezu a diagnózy: [spec 01](docs/specs/01-kontrakt-nalez.md).

## Architektura

```mermaid
flowchart LR
  user([Správce]) -->|HTTPS, Basic auth| web[web<br/>FastAPI + React]
  web -->|POST /api/v1/run| cc[cert-check]
  web -->|A2A message/send| agent[Kagent agent<br/>scrape-investigator]
  agent --> tools[kagent-tools-ro<br/>k8s + Prometheus, jen čtení]
  agent --> hub[hubble-mcp<br/>síťové toky]
  agent -.-> sc[scrape-check<br/>porovnávač]
  agent -->|LLM| claude[(Anthropic API<br/>Haiku / Sonnet)]
  cc --> k8s[(Kubernetes API)]
  cc --> pub[(veřejná adresa hostu<br/>DNS, TLS, HTTP)]
  tools --> k8s
  tools --> prom[(Prometheus)]
  hub --> relay[(Hubble Relay)]
  sc -.-> k8s
  sc -.-> prom
```

- Agent a jeho nástroje mají jen čtecí RBAC (bez `secrets`, bez `pods/exec`). cert-check čte z Secretu jen `tls.crt`.
- Nasazení: ArgoCD app of apps ([`argocd/`](argocd)), Helm chart ([`deploy/chart`](deploy/chart)), image staví GitLab CI
  ([`.gitlab-ci.yml`](.gitlab-ci.yml)) do `registry.gitlab.com/gh0stph0enix/cluster-radar/<app>`.
- Platforma (cluster, ArgoCD, kube-prometheus-stack, Cilium + Hubble, Kyverno, Kagent 0.10, Envoy Gateway) je v samostatném
  infra repu `metacentrum-cloud-repo` ([spec 10](docs/specs/10-platforma.md)).

## Výsledky

Měření agenta na scénářích se známou příčinou ([spec 31](docs/specs/31-scenare-poruch.md), [`docs/results`](docs/results)).
Kritérium úspěchu z proposalu (agent najde správnou příčinu ve více scénářích než postup bez agenta) je splněné:
agent 4/4 scénářů sady test (12/12 běhů), bez agenta 3/4. Bez agenta selže S08: Kyverno politika vypadá jako timeout.

| Měření | Model | Správně | Falešné nálezy | Průměrný čas | Průměrná cena |
|---|---|---|---|---|---|
| Sada `test` (S03, S04, S06, S08), 3 běhy | Claude Sonnet 5.5 | **12 / 12** | 0 | 21 s | 0,095 USD |
| Sada `test`, 3 běhy, agent **se scrape-check** | Claude Sonnet 5.5 | **12 / 12** | 0 | 15 s | 0,064 USD |
| Sada `dev` (DoD spec 40), agent se scrape-check | Claude Sonnet 5.5 | **7 / 7** | 0 | 16 s | 0,064 USD |
| Všechny scénáře S00–S10, 1 běh (kontrolní) | Claude Haiku 5.5 | 11 / 11 | 0 | – | – |
| Sada `test`, **bez agenta** (porovnávač + pravidla „první fail → příčina“) | – | 3 / 4 | 0 | < 1 s | 0 |

Cert-check na scénářích C00–C07 (brzy vyprší, vypršel, špatný SAN, jiný certifikát než v Secretu, chybějící Secret,
HTTP 503, host bez DNS) dává očekávané výsledky ([`scenarios/README.md`](scenarios/README.md)).

## Struktura repa

```
apps/
  cert-check/      modul 1 (Python, CLI + HTTP API, /metrics)
  chaos-check/     modul 3, řízená porucha přes Chaos Mesh a ověření alertu
  hubble-mcp/      MCP server nad Hubble pro agenta
  web/             web: FastAPI backend + React frontend v jednom image
agent/             Kagent 0.10: Agent, ModelConfig, MCP servery, kagent-tools-ro (RBAC jen čtení)
deploy/chart/      Helm chart pro aplikace (values.yaml jádro, values-web.yaml web)
argocd/            app of apps: cluster-radar, -web, -agent, -scenarios
scenarios/         scénáře S00–S10 (metriky), C-cert-check (certifikáty), K-chaos (řízená porucha), measure.py, fixtures/
docs/
  specs/           specifikace (zdroj pravdy), 00-prehled.md je rozcestník
  results/         výsledky měření
  tym/             stav a zadání pro tým
  handoff.md       provozní poznámky k clusteru
  nasazeni.md      postup nasazení
```

## Nasazení

Předpoklady (infra repo): ArgoCD, kube-prometheus-stack s release `kps`, Gateway API, Cilium + Hubble Relay, Kyverno,
Kagent 0.10.x. Postup a pasti: [`docs/nasazeni.md`](docs/nasazeni.md), [`argocd/README.md`](argocd/README.md).
Nasazení do jiného clusteru (Helm nebo ArgoCD, asi 30 minut): [`docs/onboarding.md`](docs/onboarding.md).

```bash
# jednou, tajné údaje nejsou v Gitu
kubectl -n kagent create secret generic kagent-anthropic --from-literal ANTHROPIC_API_KEY=...
kubectl -n cluster-radar create secret generic web-basic-auth --from-literal username=admin --from-literal password=...
# zbytek nasadí ArgoCD z větve main
kubectl apply -f argocd/root.yaml
```

Do clusteru jde všechno přes Git a ArgoCD (selfHeal vrací ruční změny).

## Vývoj bez clusteru

```bash
# web v demo režimu (bez cert-check a agenta, ukázková data)
cd apps/web/frontend && npm ci && npm run build
cd ../backend && RADAR_DEMO=1 STATIC_DIR=../frontend/dist \
  WEB_BASIC_AUTH_USERNAME=admin WEB_BASIC_AUTH_PASSWORD=demo uv run radar-web   # http://localhost:8080

# testy jednotlivých aplikací
cd apps/cert-check && uv run pytest
cd apps/hubble-mcp && uv run pytest
cd apps/web/backend && uv run pytest
```

Data ze scénářů pro testy bez clusteru: [`scenarios/fixtures`](scenarios/fixtures).

## Pravidla

- Spec je zdroj pravdy. Změna chování = nejdřív změna spec.
- Žádné tajné údaje v Gitu. Nikdy nečíst `tls.key`, obsah Secretů neposílat do LLM.
- Agent a jeho nástroje v clusteru nic nemění.
- Sada scénářů `test` slouží jen k měření, agenta na ní neladíme.

Licence zatím není určená.
