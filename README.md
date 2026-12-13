<p align="center"><img src="apps/web/frontend/public/logo.svg" width="96" alt="Cluster Radar"></p>

<h1 align="center">Cluster Radar</h1>

<p align="center"><b>Finds the blind spots in your Kubernetes cluster.</b><br>
Certificate, metrics-scraping and controlled-failure checks with an AI agent that finds the root cause and shows the evidence.</p>

<p align="center"><img src="docs/images/agent-demo.gif" width="860" alt="The agent finds why the payments service sends no metrics"></p>

> The `payments` service sends no metrics, yet the scrape configuration looks fine. The agent walks through the Service,
> ServiceMonitor, Prometheus and the Hubble network flows and finds the cause: a network policy nobody wrote by hand,
> because a Kyverno policy generated it. In Prometheus it looks like an ordinary timeout.

> The web UI is in Czech, so the screenshots are too.

## Why

Monitoring shows what went down. It does not show the **blind spots**: services whose metrics are never scraped,
certificates that expire without an alert, or outages no alert rule reacts to. Cluster Radar looks for them, attaches
evidence, the affected service and a confidence level to every finding, and never changes anything in the cluster.

## Modules

| | Module | What it does | AI |
|---|---|---|---|
| 🔒 | **Certificates** ([`apps/cert-check`](apps/cert-check)) | Finds TLS hosts from Ingress and Gateway API and checks each one: Secret, validity, DNS, whether the server actually serves the certificate, HTTP, and whether an expiry alert exists. Any domain outside the cluster can be checked too. | agent on demand |
| 📈 | **Metrics scraping** ([`apps/scrape-check`](apps/scrape-check)) | Walks the scrape path Service → endpoints → monitor → Prometheus → target → data and shows where it breaks. Ask "Why?" and the agent finds the cause. | agent |
| 🔥 | **Controlled failure** ([`apps/chaos-check`](apps/chaos-check)) | Takes down a service or a node (Chaos Mesh) and verifies that the expected alert fired and the services recovered. A missing alert = a blind spot. The agent designs the test from a plain description. | agent designs the test |
| 🤖 | **Radar agent** ([`agent/`](agent)) | One agent across all modules, "Ask" on every page. Read-only tools only: Kubernetes, Prometheus, Hubble, cert-check, scrape-check. It cannot see Secrets. | – |
| 🖥️ | **Web** ([`apps/web`](apps/web)) | Overview, watched domains and services, chat with the agent, failure tests, test scenarios and agent measurements. | – |

### Certificates

The server at `pay.gphoenix.eu` returns a valid certificate, but issued for a different name. The agent finds this from
the host check and the domain is added to the watched list automatically.

<img src="docs/images/certifikaty.jpg" width="860" alt="Certificates: the agent's answer about pay.gphoenix.eu">

### Controlled failure

Describe what you want to test. The agent finds the allowed namespaces, services and alert rules and proposes a test.
Once started, chaos-check causes the outage and evaluates whether the alert arrived.

<img src="docs/images/porucha-navrh.jpg" width="860" alt="Failure test proposed by the agent">

<img src="docs/images/porucha-vysledek.jpg" width="860" alt="Test result: the alert arrived after 61 s">

## Results

Measured on scenarios with a known cause ([`scenarios/`](scenarios), [`docs/results`](docs/results)):

| Measurement | Correct | False findings | Time |
|---|---|---|---|
| Agent on the test set (Claude Sonnet, 3 runs) | **12 / 12** | 0 | 15 s |
| Without the agent (comparator + rules) | 3 / 4 | 0 | < 1 s |
| Radar agent, acceptance questions (metrics, certificates, failure) | **9 / 9** | 0 | 7–40 s |
| Controlled outage of a service / worker | alert after 40 s / 50 s | – | – |
| CPU overload | no alert → **blind spot** found | – | – |

<img src="docs/images/stav-projektu.png" width="860" alt="Project status">

## How it works

```mermaid
flowchart LR
  user([Operator]) -->|HTTPS| web[web<br/>FastAPI + React]
  web --> cc[cert-check]
  web --> sc[scrape-check]
  web --> ch[chaos-check]
  web -->|A2A| agent[Kagent agent radar]
  agent --> tools[kagent-tools-ro<br/>k8s + Prometheus, read-only]
  agent --> hub[hubble-mcp<br/>network flows]
  agent --> sc
  agent --> cc
  agent -->|LLM| claude[(Claude)]
  ch -->|Chaos Mesh| k8s[(Kubernetes)]
  cc --> k8s
  tools --> k8s
  tools --> prom[(Prometheus)]
  hub --> relay[(Hubble Relay)]
```

- Deterministic checks say **where** it breaks, the agent says **why**.
- The agent and its tools have read-only RBAC (no `secrets`, no `pods/exec`). cert-check returns only public
  certificate data.
- Controlled failures run only in namespaces labelled `cluster-radar/chaos=allowed`, never on the control plane, and
  always after confirmation.
- All modules share one finding format: [spec 01](docs/specs/01-kontrakt-nalez.md).

## Try it

**Without a cluster** (web with sample data):

```bash
cd apps/web/frontend && npm ci && npm run build
cd ../backend && RADAR_DEMO=1 STATIC_DIR=../frontend/dist \
  WEB_BASIC_AUTH_USERNAME=admin WEB_BASIC_AUTH_PASSWORD=demo uv run radar-web   # http://localhost:8080
```

**In your own cluster** (Helm or ArgoCD, about 30 minutes): [`docs/onboarding.md`](docs/onboarding.md) (in Czech).
You need kube-prometheus-stack and Kagent; Cilium + Hubble, Chaos Mesh and cert-manager are optional.

**Tests:** `uv run pytest` in `apps/cert-check`, `apps/scrape-check`, `apps/chaos-check`, `apps/hubble-mcp`
and `apps/web/backend`.

## Repository layout

```
apps/
  cert-check/      certificates (Python, HTTP API, MCP, /metrics)
  scrape-check/    metrics scrape comparator (MCP, HTTP API)
  chaos-check/     controlled failure via Chaos Mesh, node outage, alert verification
  hubble-mcp/      MCP server over Hubble for the agent
  web/             FastAPI backend + React frontend in one image
agent/             Kagent: radar and scrape-investigator agents, MCP servers, read-only RBAC
deploy/chart/      Helm chart
argocd/            ArgoCD app of apps
scenarios/         broken services with a known cause (measurement), demo e-shop, failure tests, fixtures
docs/
  specs/           specifications (00-prehled.md is the index)
  results/         measurement results
  onboarding.md    deploying to another cluster
```

The specifications and other documentation are in Czech.

## Team

Semester project for the course **ENC-AI Artificial Intelligence**.

- **Jakub Kaderka**: platform, deployment, web, controlled failure
- **Anna Gurina**: certificate checks
- **Adam Žingor**: AI agent, Hubble MCP
- **Iana Tugusheva**: metrics scrape checks, failure scenarios, measurement

No license has been chosen yet.
