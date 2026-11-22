# Nasazení Cluster Radar – stav a postup

Stav k 22. 11. 2026. Ověřeno proti cloud clusteru (Talos, K8s 1.37.1) přes `kubectl apply --dry-run=server`.

## Co je hotové a ověřené

| Část | Stav |
|---|---|
| `deploy/chart` (cert-check, hubble-mcp; scrape-check a web vypnuté) | `helm lint` OK, dry-run na clusteru OK |
| `agent/` (Kagent 0.10, `kagent.dev/v1alpha2`) | dry-run na clusteru OK, CRD i Secret `kagent-anthropic` na clusteru jsou |
| `kagent-tools-ro` | image 0.2.1 jako vestavěná instance, názvy nástrojů ověřeny `tools/list` |
| `scenarios/` S00–S10 | `kubectl kustomize` OK, CRD (ServiceMonitor, ClusterPolicy) na clusteru jsou |
| `argocd/` app of apps | dry-run na clusteru OK |
| Infra (repo metacentrum-cloud-repo) | ArgoCD, kps, Kyverno, Kagent 0.10.0, Cilium 1.20.5 + Hubble Relay, Envoy Gateway `radar`, Longhorn: vše Synced/Healthy |

Zjištěno na clusteru a opraveno v repu:
- Prometheus Service je `kps-kube-prometheus-stack-prometheus` (ne `kps-prometheus`).
- Kagent 0.10.0 má kagent-tools 0.2.1. Příznak `--read-only` odebere všechny `k8s_*` nástroje, proto se nepoužívá (zápis blokuje RBAC).

## Postup nasazení

1. `git push origin main`. GitLab označí MR jako Merged.
2. CI (`.gitlab-ci.yml`) na `main` sestaví a pushne image `cert-check`, `hubble-mcp` s tagy `<sha>` a `main`.
   Zkontroluj pipeline a že v projektu běží shared runnery.
3. Jednorázově (z jump serveru): `kubectl apply -f argocd/root.yaml`.
   Lepší varianta: přidat Application `cluster-radar-root` do infra repa `platform/apps/`.
4. Kontrola:
   ```
   kubectl -n argocd get applications
   kubectl -n cluster-radar get pods
   kubectl -n kagent get agent,remotemcpserver,modelconfig
   kubectl get ns | grep scn-
   kubectl auth can-i get secrets --as=system:serviceaccount:kagent:kagent-tools-ro -A   # musí být no
   ```
5. Dotaz na agenta: `kubectl -n kagent port-forward svc/kagent-ui 8080:8080`, agent `scrape-investigator`.

## Co chybí

| Co | Kdo / spec | Dopad |
|---|---|---|
| `apps/scrape-check` (MCP `scrape_check`) | Jana, spec 30 | Agent nemá porovnávač, RemoteMCPServer `scrape-check` bude nedostupný. Po dodání: `components.scrapeCheck.enabled: true`. |
| `apps/web` backend + frontend | nepřiřazeno, spec 50 | Bez webu se demo ovládá přes Kagent UI. Po dodání zapnout ve `values-web.yaml` a vytvořit Secret `web-basic-auth`. |
| `scenarios/measure.py`, `docs/results/` | Jana + Adam, spec 31 | Měření. |
| `hack/kind/` | Jakub, spec 11 | Lokální prostředí. |
| Health check `argoproj.io/Application` v `argocd-cm` | infra repo | Bez něj sync waves mezi Application nefungují (viz `argocd/README.md`). Neblokuje. |
| Vestavěná `kagent-tools` má cluster-admin | infra repo (`values/kagent.yaml`) | Agent ji nepoužívá. Doporučeno ji vypnout nebo omezit RBAC (název hodnoty ověřit v chartu kagent 0.10.0). |
| Image tag `main` + `imagePullPolicy: Always` | – | Nový build se projeví až po restartu podu. Pro měření a demo připnout `global.imageTag` na sha. |
