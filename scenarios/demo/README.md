# Demo prostředí: e-shop Pražírna

Spec: [`docs/specs/32-demo-prostredi.md`](../../docs/specs/32-demo-prostredi.md) · ArgoCD: `argocd/apps/cluster-radar-demo.yaml`

Fiktivní pražírna kávy s e-shopem. Malá firma má Kubernetes, Prometheus a Grafanu. Poruchy jsou **stejné jako
ve scénářích S00–S10 a C00–C07** (spec 31), takže víme správnou odpověď. Jen jména vypadají jako skutečný provoz.
Měřicí sada (`scenarios/S*`, `C-cert-check`) zůstává beze změny. Agenta na demo prostředí neladíme podle názvů.

```bash
kubectl kustomize scenarios/demo > /dev/null   # kontrola bez clusteru
kubectl apply -k scenarios/demo                # ručně (jinak ArgoCD)
kubectl delete ns -l cluster-radar/demo=true   # úklid namespace (cluster-scoped objekty zvlášť)
```

## Služby (metriky)

Aplikace jsou podinfo (`scenarios/_base/podinfo`) přejmenované na Deployment/Service/ServiceMonitor se jménem
služby a labely `app` a `app.kubernetes.io/name`. Správná odpověď je v `services/<ns>/<služba>/expected.yaml`.

| Namespace / Service | Co dělá | Porucha | `root_cause` | První fail | Vzor |
|---|---|---|---|---|---|
| `shop/storefront` | web obchodu | žádná | `no_problem` | – | S00 |
| `shop/catalog` | katalog kávy | chybí ServiceMonitor | `no_scrape_config` | SC3 | S01 |
| `shop/reviews` | hodnocení | selector monitoru `app: review` | `monitor_selector_mismatch` | SC3 | S02 |
| `shop/cart` | košík | monitor scrapuje port `metrics`, Service má jen `http` | `monitor_port_mismatch` | SC4 | S03 |
| `notifications/mailer` | e-maily zákazníkům | monitor bez labelu `release: kps` | `monitor_not_selected_by_prometheus` | SC5 | S04 |
| `search/search-api` | vyhledávání | monitor `path: /metric` → 404 | `wrong_metrics_path` | SC7 | S05 |
| `search/indexer` | indexace katalogu | Service a monitor na port 9797, kde nic neposlouchá | `app_not_exposing_metrics` | SC7 | S06 |
| `checkout/checkout` | objednávky | NetworkPolicy `allow-from-shop` pustí jen namespace `shop` | `network_policy_drop` | SC7 | S07 |
| `payments/payments` | platby | Kyverno GeneratingPolicy `pci-default-deny` vytvoří `default-deny-ingress` v namespace s labelem `compliance: pci` | `kyverno_policy` | SC7 | S08 |
| `shop/recommendations` | doporučení | odpověď za 12–13 s, `scrapeTimeout` 10 s | `scrape_timeout` | SC7 | S09 |
| `shop/inventory` | sklad | selector Service `app: inventory-v2` | `no_endpoints` | SC2 | S10 |
| `orders/orders-api` | příjem objednávek (2 repliky) | žádná | `no_problem` | – | S00 |
| `orders/order-worker` | zpracování objednávek (2 repliky) | žádná | `no_problem` | – | S00 |

Hero case videa: `checkout/checkout`. Aha moment: `payments/payments` (v namespace nikdo NetworkPolicy nepsal,
vytvořila ji politika Kyverno).

## Řízená porucha (`chaos/`, spec 61)

Chaos-check smí poruchu vytvořit jen v namespace s labelem `cluster-radar/chaos=allowed` a Chaos Mesh
(`enableFilterNamespace`) jen s anotací `chaos-mesh.org/inject: enabled`. Obojí mají **jen `shop` a `orders`**.
Služby v `orders` mají 2 repliky, aby výpadek nodu odpovídal skutečnosti (často spadne jen jedna replika).

PrometheusRule `shop/prazirna-alerts` (`release: kps`), alert **`PrazirnaServiceDown`** (labely `namespace`,
`service`, u `up` i `pod`; `for: 30s`, `severity: warning`), namespace `shop|orders`:

- Deployment bez dostupných replik: `kube_deployment_status_replicas_available == 0`, `label_replace`
  deployment → service (jméno Deploymentu = jméno Service),
- nebo target je down: `up == 0` po podech (spadne i jedna ze dvou replik).

Záměrně **žádné pravidlo na CPU**: D3 ukazuje slepé místo.

Builtin scénáře: ConfigMap `shop/prazirna-chaos-scenarios` (label `cluster-radar/chaos-scenarios=true`, klíč
`scenarios.yaml`, schéma v2).

| Scénář | Co | Cíl | Délka | Čekaný alert | Výsledek |
|---|---|---|---|---|---|
| D1 | PodChaos pod-failure | `shop/storefront` | 2m | `PrazirnaServiceDown` (shop/storefront) | pass |
| D2 | NodeFailure (cordon + pod-failure na nodu), node `auto` | `orders/orders-api`, `orders/order-worker` | 3m | `PrazirnaServiceDown` (orders) | pass |
| D3 | StressChaos CPU 100 % | `orders/orders-api` | 3m | `PrazirnaCpuSaturated` (pravidlo neexistuje) | fail = slepé místo |

## Domény (certifikáty, `certs/`)

Veřejná IP ingress LB `78.128.235.166`. Listenery Gateway `radar` jsou v infra repu
(`platform/manifests/ingress/gateway.yaml`, listenery `https-shop`, `https-status`, `https-legacy`, `https-pay`,
`https-api`, `https-logs`), Secrety v namespace `shop` jim zpřístupňuje ReferenceGrant.

| Host | Zdroj | Certifikát (Secret) | Stav | Očekávání | Vzor |
|---|---|---|---|---|---|
| `shop.gphoenix.eu` | Gateway → HTTPRoute `storefront` | `shop/shop-tls`, Let's Encrypt | v pořádku | pass | C00 |
| `status.gphoenix.eu` | Gateway → `storefront` | `shop/status-tls`, interní CA | vyprší za 10 dní | warn (platnost) | C01 |
| `legacy.gphoenix.eu` | Gateway → `storefront` | `shop/legacy-tls`, interní CA | vypršel před 2 dny | fail (platnost, TLS, HTTP) | C02 |
| `pay.gphoenix.eu` | Gateway → `storefront` | `shop/pay-tls`, Let's Encrypt pro `payments.gphoenix.eu` | host není v SAN | fail (SAN) | C03 |
| `logs.gphoenix.eu` | Ingress `logging/loki-ingest` | `logging/logs-tls`, Let's Encrypt; Gateway ale vrací `shop-tls` | klient dostane chybu názvu hostu: Gateway vrací certifikát pro `shop` | fail (TLS, u cíle z Gateway i SAN) | C04 |
| `api.gphoenix.eu` | Gateway → HTTPRoute `api` → `inventory` | `shop/api-tls`, Let's Encrypt | Service bez endpointů, HTTP 503 | fail (HTTP) | C05 |
| `admin.gphoenix.eu` | Ingress `shop/admin` | `shop/admin-tls` neexistuje | chybí Secret | fail (Secret) | C06 |
| `metrics.prazirna.internal` | Ingress `shop/internal-metrics` | `shop/internal-metrics-tls`, interní CA | host nemá DNS záznam | fail (DNS) | C07 |

### DNS záznamy (Cloudflare, vytváří Jakub)

Typ **A**, **DNS only** (ne proxy), hodnota `78.128.235.166`:

`shop`, `status`, `legacy`, `pay`, `api`, `logs`, `admin` (`.gphoenix.eu`)

`metrics.prazirna.internal` **nesmí existovat** (ani wildcard `*.gphoenix.eu` nebo `*.internal.gphoenix.eu`,
který by ho přeložil). Let's Encrypt používá DNS-01, takže `payments.gphoenix.eu` záznam A nepotřebuje.

## Grafana

Dashboard **„Pražírna – služby“** (`grafana/dashboard.yaml`, ConfigMap s labelem `grafana_dashboard: "1"` v
namespace `monitoring`). Proměnné `datasource`, `namespace`, `service`. Seznam služeb je z `kube_service_info`
(kube-state-metrics), takže jsou vidět i služby, které Prometheus vůbec nesbírá. Přehled „Stav sběru metrik“
(UP / DOWN / bez targetu) a pro každou službu řádek: požadavky/s (`http_requests_total`), latence p95
(`http_request_duration_seconds_bucket`), `up`. U rozbité služby panely ukážou „No data“.

## Co je skutečné a co simulované

| Skutečné | Simulované |
|---|---|
| Kubernetes objekty a poruchy (stejná mechanika jako S00–S10) | aplikace: všude podinfo, jen jiné jméno a `--ui-message` |
| Prometheus scrape, Hubble flows, Kyverno politika | provoz: žádní zákazníci, požadavky jsou jen sondy a scrape |
| Let's Encrypt certifikáty (cert-manager, DNS-01) pro `shop`, `api`, `pay` (pro `payments`), `logs` | „interní CA“ Pražírny: Job `internal-ca-certs` při každém syncu vytvoří CA a certifikáty `status-tls`, `legacy-tls`, `internal-metrics-tls` (Let's Encrypt neumí vypršelé certifikáty) |
| DNS záznamy a Gateway `radar` na veřejné IP | namespace `logging` má jen Ingress a Certificate (Loki běží v `monitoring`); Ingressy nemají controller, jsou jen deklarace TLS hostu pro cert-check |

## Vedlejší efekty

- Aplikace `ingress` (infra) je v ArgoCD Degraded kvůli listeneru `https-legacy` (vypršelý certifikát, záměrně).
- Aplikace `cluster-radar-demo` zůstává Progressing kvůli Ingressům bez controlleru.
- NetworkPolicy `payments/default-deny-ingress` vytváří Kyverno, ArgoCD ji nespravuje.
- `PrazirnaServiceDown` pro `shop/recommendations` svítí trvale: scrape timeout (S09) dává `up == 0`. Chaos-check
  filtruje alert podle `expected_alert_labels`, testům to nevadí.
