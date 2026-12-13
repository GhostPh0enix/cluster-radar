<p align="center"><img src="apps/web/frontend/public/logo.svg" width="96" alt="Cluster Radar"></p>

<h1 align="center">Cluster Radar</h1>

<p align="center"><b>Slepé místo v Kubernetes najde za vás.</b><br>
Kontroly certifikátů, sběru metrik a řízené poruchy s AI agentem, který hledá příčinu i s důkazem.</p>

<p align="center"><img src="docs/images/agent-demo.gif" width="860" alt="Agent najde, proč ze služby payments nechodí metriky"></p>

> Ze služby `payments` nechodí metriky, konfigurace sběru přitom vypadá v pořádku. Agent projde Service,
> ServiceMonitor, Prometheus a síťové toky v Hubble a najde příčinu: síťovou politiku, kterou nikdo ručně nepsal,
> protože ji vygenerovala politika Kyverno. V Prometheu to vypadá jako obyčejný timeout.

## Proč

Monitoring ukáže, co spadlo. Neukáže **slepá místa**: služby, ze kterých se metriky vůbec nesbírají, certifikáty, které
vyprší bez alertu, nebo výpadky, na které žádné pravidlo nereaguje. Cluster Radar je hledá, ke každému nálezu přidá
důkaz, dotčenou službu a míru jistoty a v clusteru nic nemění.

## Moduly

| | Modul | Co dělá | AI |
|---|---|---|---|
| 🔒 | **Certifikáty** ([`apps/cert-check`](apps/cert-check)) | Najde TLS hosty z Ingress a Gateway API a u každého ověří Secret, platnost, DNS, že server certifikát opravdu vrací, HTTP a existenci alertu na vypršení. Libovolnou doménu jde zkontrolovat i mimo cluster. | agent na vyžádání |
| 📈 | **Sběr metrik** ([`apps/scrape-check`](apps/scrape-check)) | Projde cestu sběru Service → endpointy → monitor → Prometheus → target → data a ukáže, kde se láme. Na „Proč?“ agent najde příčinu. | agent |
| 🔥 | **Řízená porucha** ([`apps/chaos-check`](apps/chaos-check)) | Vyvolá výpadek služby nebo nodu (Chaos Mesh) a ověří, že přišel očekávaný alert a služby se obnovily. Chybějící alert = slepé místo. Test navrhne agent podle popisu. | agent navrhne test |
| 🤖 | **Agent radar** ([`agent/`](agent)) | Jeden agent nad všemi moduly, „Zeptat se“ na každé stránce. Jen čtecí nástroje: Kubernetes, Prometheus, Hubble, cert-check, scrape-check. Secrety nevidí. | – |
| 🖥️ | **Web** ([`apps/web`](apps/web)) | Přehled, sledované domény a služby, chat s agentem, testy poruch, testovací scénáře a měření agenta. | – |

### Certifikáty

Server na `pay.gphoenix.eu` vrací platný certifikát, jenže vystavený na jiné jméno. Agent to zjistí z kontroly hostu
a doména se sama přidá mezi sledované.

<img src="docs/images/certifikaty.jpg" width="860" alt="Certifikáty: odpověď agenta k pay.gphoenix.eu">

### Řízená porucha

Popíšete, co chcete otestovat. Agent najde povolené namespace, služby a pravidla alertů a navrhne test. Po spuštění
chaos-check vyvolá výpadek a vyhodnotí, jestli alert přišel.

<img src="docs/images/porucha-navrh.jpg" width="860" alt="Návrh testu poruchy od agenta">

<img src="docs/images/porucha-vysledek.jpg" width="860" alt="Výsledek testu: alert přišel za 61 s">

## Výsledky

Měření na scénářích se známou příčinou ([`scenarios/`](scenarios), [`docs/results`](docs/results)):

| Měření | Správně | Falešné nálezy | Čas |
|---|---|---|---|
| Agent na testovací sadě (Claude Sonnet, 3 běhy) | **12 / 12** | 0 | 15 s |
| Bez agenta (porovnávač + pravidla) | 3 / 4 | 0 | < 1 s |
| Agent radar, akceptační dotazy (metriky, certifikáty, porucha) | **9 / 9** | 0 | 7–40 s |
| Řízený výpadek služby / workeru | alert za 40 s / 50 s | – | – |
| Přetížené CPU | alert nepřišel → **slepé místo** odhaleno | – | – |

<img src="docs/images/stav-projektu.png" width="860" alt="Stav projektu">

## Jak to funguje

```mermaid
flowchart LR
  user([Správce]) -->|HTTPS| web[web<br/>FastAPI + React]
  web --> cc[cert-check]
  web --> sc[scrape-check]
  web --> ch[chaos-check]
  web -->|A2A| agent[Kagent agent radar]
  agent --> tools[kagent-tools-ro<br/>k8s + Prometheus, jen čtení]
  agent --> hub[hubble-mcp<br/>síťové toky]
  agent --> sc
  agent --> cc
  agent -->|LLM| claude[(Claude)]
  ch -->|Chaos Mesh| k8s[(Kubernetes)]
  cc --> k8s
  tools --> k8s
  tools --> prom[(Prometheus)]
  hub --> relay[(Hubble Relay)]
```

- Deterministické kontroly řeknou **kde** se problém láme, agent řekne **proč**.
- Agent a jeho nástroje mají jen čtecí RBAC (bez `secrets`, bez `pods/exec`). cert-check vrací jen veřejné údaje
  o certifikátu.
- Řízená porucha jen v namespace s labelem `cluster-radar/chaos=allowed`, nikdy na control plane, vždy s potvrzením.
- Výstup všech modulů má jednotný formát nálezu: [spec 01](docs/specs/01-kontrakt-nalez.md).

## Vyzkoušení

**Bez clusteru** (web s ukázkovými daty):

```bash
cd apps/web/frontend && npm ci && npm run build
cd ../backend && RADAR_DEMO=1 STATIC_DIR=../frontend/dist \
  WEB_BASIC_AUTH_USERNAME=admin WEB_BASIC_AUTH_PASSWORD=demo uv run radar-web   # http://localhost:8080
```

**Do vlastního clusteru** (Helm nebo ArgoCD, asi 30 minut): [`docs/onboarding.md`](docs/onboarding.md).
Potřeba je kube-prometheus-stack a Kagent, volitelně Cilium + Hubble, Chaos Mesh a cert-manager.

**Testy:** `uv run pytest` v `apps/cert-check`, `apps/scrape-check`, `apps/chaos-check`, `apps/hubble-mcp`
a `apps/web/backend`.

## Struktura repa

```
apps/
  cert-check/      certifikáty (Python, HTTP API, MCP, /metrics)
  scrape-check/    porovnávač sběru metrik (MCP, HTTP API)
  chaos-check/     řízená porucha přes Chaos Mesh, výpadek nodu, ověření alertu
  hubble-mcp/      MCP server nad Hubble pro agenta
  web/             FastAPI backend + React frontend v jednom image
agent/             Kagent: agenti radar a scrape-investigator, MCP servery, RBAC jen pro čtení
deploy/chart/      Helm chart
argocd/            ArgoCD app of apps
scenarios/         rozbité služby se známou příčinou (měření), demo e-shop, testy poruch, fixtures
docs/
  specs/           specifikace (00-prehled.md je rozcestník)
  results/         výsledky měření
  onboarding.md    nasazení do jiného clusteru
```

## Tým

Semestrální projekt předmětu **ENC-AI Umělá inteligence**.

- **Jakub Kaderka**: platforma, nasazení, web, řízená porucha
- **Anna Gurina**: kontrola certifikátů
- **Adam Žingor**: AI agent, Hubble MCP
- **Iana Tugusheva**: kontrola sběru metrik, scénáře poruch, měření

Licence zatím není určená.
