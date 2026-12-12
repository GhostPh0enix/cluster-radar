# deploy/chart – Helm chart cluster-radar

Nasazuje aplikace z `apps/` do namespace `cluster-radar`. Do clusteru nasazuje jen ArgoCD (`argocd/`).

| Komponenta (`components.*`) | Výchozí | Service | RBAC |
|---|---|---|---|
| `certCheck` | zapnuto | `cert-check:8080` | ClusterRole: ingresses, gateways, httproutes (get, list), secrets (get) |
| `hubbleMcp` | zapnuto | `hubble-mcp:8080` | žádné (token se nepřipojuje) |
| `scrapeCheck` | vypnuto (aplikace zatím není) | `scrape-check:8080` | ClusterRole podle spec 30, bez secrets |
| `chaosCheck` | zapnuto | `chaos-check:8080` | ClusterRole podle spec 61: podchaos, stresschaos (get, list, create, delete, patch), networkpolicies (get, list, create, delete), nodes (get, list, patch), services, pods, namespaces, configmaps (get, list). Jediná komponenta se zápisem, kde smí, hlídá kód |
| `webBackend` | vypnuto (spec 50, aplikace zatím není) | `web-backend:8080` | žádné; PVC 1 Gi `/data`, Secret `web-basic-auth` |
| `webFrontend` | vypnuto | `web-frontend:8080` | žádné |

Navíc: ServiceMonitor + PrometheusRule pro cert-check (label `release: kps`), HTTPRoute pro web (`web.httpRoute`).

Image: `<global.imageRegistry>/<image>:<global.imageTag>`, stejné jméno jako v `.gitlab-ci.yml`
(`apps/web/backend` -> `web-backend`). CI pushuje `:<krátké sha>` a `:main`.

## Dvě ArgoCD Application nad jedním chartem

- `cluster-radar`: `values.yaml` (jádro).
- `cluster-radar-web`: `values.yaml` + `values-web.yaml` (jen web).

Objekty nemají prefix release, proto každá komponenta smí být zapnutá jen v jedné z nich.

## Lokálně

```bash
helm lint deploy/chart
helm template cluster-radar deploy/chart -n cluster-radar
helm template cluster-radar-web deploy/chart -n cluster-radar -f deploy/chart/values-web.yaml \
  --set components.webBackend.enabled=true
```

## Pozor

- `apps/cert-check/deploy/prometheusrule.yaml` je zkopírovaný do `templates/cert-check-prometheusrule.yaml`. Při změně upravit oba.
- Tag `main` + `imagePullPolicy: Always`: nový image se projeví až po restartu podu. Pro měření a demo připni sha
  (`global.imageTag` v Application).
- Žádná NetworkPolicy. cert-check potřebuje egress na veřejné adresy hostů :443, hubble-mcp na `hubble-relay.kube-system:80`.
