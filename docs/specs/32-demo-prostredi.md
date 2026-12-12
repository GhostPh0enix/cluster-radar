# 32 – Demo prostředí (realistické služby a domény)

**Osoby:** Jana (služby a metriky), Anna (certifikáty), Jakub (Gateway, DNS, Grafana) · **Adresář:** `scenarios/demo/`

**Cíl:** Video a proklikání webu ukazují služby a domény, které vypadají jako skutečný provoz malé firmy, ne `scn-07`.
Poruchy jsou stejné jako ve spec 31 (víme, jaká je správná odpověď), jen v realistickém prostředí.

**Neměnit:** scénáře S00–S10 a C00–C07 zůstávají beze změny jako měřicí sada (spec 31, výsledky 12/12 a 3/4).
Agenta na demo prostředí neladíme podle konkrétních názvů.

## Příběh

E-shop **Pražírna** (pražírna kávy, prodej online). Tým má Kubernetes, Prometheus a Grafanu. Aplikace jsou podinfo
(`scenarios/_base/podinfo`) s realistickými jmény Deploymentů, Service a labelů `app.kubernetes.io/name`.

## Služby (metriky)

| Namespace / Service | Co dělá | Porucha | Správná příčina | Vzor |
|---|---|---|---|---|
| `shop/storefront` | web obchodu | žádná | `no_problem` | S00 |
| `shop/catalog` | katalog kávy | chybí ServiceMonitor | `no_scrape_config` | S01 |
| `shop/reviews` | hodnocení | selector monitoru `app: review` | `monitor_selector_mismatch` | S02 |
| `shop/cart` | košík | monitor scrapuje port `metrics`, Service má `http` | `monitor_port_mismatch` | S03 |
| `notifications/mailer` | e-maily zákazníkům | monitor bez `release: kps` | `monitor_not_selected_by_prometheus` | S04 |
| `search/search-api` | vyhledávání | `path: /metric` | `wrong_metrics_path` | S05 |
| `search/indexer` | indexace katalogu | port 9797 bez aplikace | `app_not_exposing_metrics` | S06 |
| `checkout/checkout` | objednávky | NetworkPolicy `allow-from-shop` pustí jen namespace `shop` | `network_policy_drop` | S07 |
| `payments/payments` | platby | Kyverno GeneratingPolicy `pci-default-deny` vytvoří default-deny v namespace s labelem `compliance: pci` | `kyverno_policy` | S08 |
| `shop/recommendations` | doporučení | odpověď za 12 s, scrapeTimeout 10 s | `scrape_timeout` | S09 |
| `shop/inventory` | sklad | selector Service `app: inventory-v2` | `no_endpoints` | S10 |
| `orders/orders-api` | příjem objednávek (2 repliky) | žádná | `no_problem` | S00 |
| `orders/order-worker` | zpracování objednávek (2 repliky) | žádná | `no_problem` | S00 |

Každá služba má `expected.yaml` jako ve spec 31. Hero case videa: `checkout/checkout`, aha moment: `payments/payments`.
Služby v `orders` (zdravé, 2 repliky) jsou cíl řízené poruchy, viz spec 61 a `scenarios/demo/chaos/`.

## Domény (certifikáty)

Veřejná IP ingress LB je `78.128.235.166`. Záznamy v Cloudflare jsou **DNS only** (ne proxy), A → LB. Vytváří Jakub.
Skutečné certifikáty vystavuje cert-manager (`ClusterIssuer letsencrypt`, DNS-01 přes Cloudflare). Co Let's Encrypt
neumí (vypršení), řeší self-signed certifikát „interní CA“ (`scenarios/C-cert-check/gen_certs.py`).

| Host | Zdroj | Stav | Očekávání | Vzor |
|---|---|---|---|---|
| `shop.gphoenix.eu` | Gateway listener, HTTPRoute → `shop/storefront` | Let's Encrypt, v pořádku | pass | C00 |
| `status.gphoenix.eu` | Gateway | self-signed, vyprší za 10 dní | warn (platnost) | C01 |
| `legacy.gphoenix.eu` | Gateway | self-signed, vypršel před 2 dny | fail (platnost, TLS, HTTP) | C02 |
| `pay.gphoenix.eu` | Gateway | Let's Encrypt, ale vystavený pro `payments.gphoenix.eu` | fail (host není v SAN) | C03 |
| `logs.gphoenix.eu` | Ingress `logging/loki-ingest` se Secretem z cert-manageru, Gateway listener vrací `shop-tls` (certifikát pro shop) | fail (TLS nesedí, klient vidí chybu hostu) | C04 |
| `api.gphoenix.eu` | Gateway, HTTPRoute → `shop/inventory` (bez endpointů) | Let's Encrypt v pořádku, HTTP 503 | fail (HTTP) | C05 |
| `admin.gphoenix.eu` | Ingress odkazuje na neexistující Secret `admin-tls` | fail (Secret) | C06 |
| `metrics.prazirna.internal` | Ingress, host bez DNS záznamu | fail (DNS) | C07 |

Listenery Gateway `radar` jsou v infra repu (`platform/manifests/ingress/gateway.yaml`). Ingressy, HTTPRoute,
Certificate a Secrety v `scenarios/demo/certs/`.

## Grafana

Dashboard **„Pražírna – služby“** (ConfigMap s labelem `grafana_dashboard: "1"` v namespace `monitoring`):
proměnná `namespace` a `service` (z `up{namespace=~"shop|orders|checkout|payments|search|notifications"}` a ServiceMonitorů),
panely: požadavky/s (`http_requests_total` podinfo), latence p95, `up`. U rozbité služby ukáže „No data“.

## Nasazení

ArgoCD aplikace `cluster-radar-demo` (`argocd/apps/cluster-radar-demo.yaml`) → `scenarios/demo`.
Web (spec 51) má demo prostředí jako výchozí seznam služeb ve Sběru metrik a v Scénářích.
