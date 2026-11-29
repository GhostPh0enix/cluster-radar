# 10 – Platforma

**Osoba:** Jakub · **Termín:** 23. 11.

**Cíl:** Cloud cluster, do kterého ArgoCD nasadí Cluster Radar z tohoto repa.

## Cluster

| Položka | Hodnota |
|---|---|
| Kde | MetaCentrum Cloud (OpenStack, CESNET) |
| OS | Talos Linux |
| Nody | 3 control plane, 5 worker |
| Přístup týmu | kubeconfig jen pro čtení (ClusterRole `view`) |
| Infra manifesty | Jiné repo. Toto repo obsahuje jen `argocd/` a `deploy/chart/`. |

## Komponenty

| Komponenta | Požadavek | Kontrola hotovo |
|---|---|---|
| Cilium | CNI, vynucuje NetworkPolicy i CiliumNetworkPolicy | `cilium status` OK |
| Hubble | Relay jako Service `hubble-relay.kube-system:80`, Hubble UI | `hubble observe --last 10` vrací flows |
| Tetragon | Nainstalovaný. Projekt ho nepoužívá. | Pody běží |
| Gateway API | Implementace: Cilium nebo Envoy Gateway (rozhodne Jakub) | HTTPRoute na `radar.<doména>` odpovídá |
| cert-manager | ClusterIssuer Let's Encrypt, DNS01 přes Cloudflare token | Certifikát pro `radar.<doména>` je Ready |
| ArgoCD | App of apps `cluster-radar-root` → `argocd/apps/`: `cluster-radar`, `cluster-radar-web` (`deploy/chart`), `cluster-radar-agent` (`agent/`), `cluster-radar-scenarios` (`scenarios/`). Health check pro `Application` v `argocd-cm` (viz `argocd/README.md`). | Všechny Synced |
| kube-prometheus-stack | Helm release **`kps`**, namespace `monitoring`. Výchozí selektory: Prometheus vybírá monitory s labelem `release: kps`. | Scénář S04 závisí na tomto labelu |
| Loki + Alloy | Logy všech podů do Loki | V Grafaně jdou logy z `cluster-radar` |
| Grafana | Součást kps. Datasource Prometheus a Loki. | |
| Kyverno | Nainstalované. Bez vlastních politik (politiky přidají jen scénáře). | |
| Kagent + kagent-tools | Kagent v0.10.x (CRD `kagent.dev/v1alpha2`), namespace `kagent`, vestavěné tools `--read-only` + `rbac.readOnly` | Agent ze spec 40 odpovídá |
| Registry | GitLab Container Registry (návrh, viz otevřené otázky) | Pull image bez přihlašovacích údajů |

## Tajné údaje

Nejjednodušší varianta: Jakub vytvoří Secrety ručně. Nejsou v Gitu.

```
kubectl -n kagent create secret generic kagent-anthropic --from-literal ANTHROPIC_API_KEY=...
kubectl -n cluster-radar create secret generic web-basic-auth --from-literal username=... --from-literal password=...
kubectl -n cert-manager create secret generic cloudflare-token --from-literal api-token=...
```

## Úkoly

- [x] Talos cluster v OpenStacku
- [x] Cilium, Hubble, Tetragon
- [x] Gateway API + cert-manager + Cloudflare
- [x] ArgoCD + app of apps (`kubectl apply -f argocd/root.yaml`)
- [x] kps, Loki, Alloy, Grafana
- [x] Kyverno, Kagent
- [x] Helm chart `deploy/chart` (aplikace ze spec 20, 30, 41, 50 + PrometheusRule ze spec 20)
- [x] ~~Kubeconfig jen pro čtení pro tým~~ nahrazeno: tým pracuje přes web a MR, do clusteru jen Jakub (anti-DDoS e-INFRA, `CLAUDE.md`)
- [x] Chaos Mesh pro modul 3 (spec 60)
