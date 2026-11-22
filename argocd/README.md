# argocd/ – App of apps

```
argocd/
  root.yaml                     Application cluster-radar-root -> argocd/apps (jediná ručně aplikovaná)
  apps/
    cluster-radar.yaml          wave 0  deploy/chart, values.yaml           -> ns cluster-radar (cert-check, hubble-mcp, scrape-check)
    cluster-radar-web.yaml      wave 1  deploy/chart, + values-web.yaml     -> ns cluster-radar (web backend, frontend, HTTPRoute)
    cluster-radar-agent.yaml    wave 2  agent/*.yaml                        -> ns kagent (Kagent v0.10 zdroje, kagent-tools-ro)
    cluster-radar-scenarios.yaml wave 3 scenarios/ (kustomize)              -> ns scn-00 … scn-10
```

Repo: `https://gitlab.com/Gh0stPh0enix/cluster-radar.git`, větev `main`.

## Zavedení

```bash
kubectl -n kagent create secret generic kagent-anthropic --from-literal ANTHROPIC_API_KEY=...
kubectl -n cluster-radar create secret generic web-basic-auth --from-literal username=... --from-literal password=...
kubectl apply -f argocd/root.yaml
```

## Předpoklady z infra repa (spec 10)

- ArgoCD, kube-prometheus-stack (release `kps`), Gateway API, Cilium + Hubble Relay, Kyverno, Kagent v0.10.x (CRD kagent.dev/v1alpha2 + controller).
- Repo musí být pro ArgoCD čitelné (veřejné, nebo repo credentials v ArgoCD).
- **Sync waves mezi Application** fungují jen s health checkem pro `argoproj.io/Application`, který ArgoCD od 1.8
  ve výchozím stavu nemá. Do `argocd-cm` (infra repo) přidat:

```yaml
resource.customizations.health.argoproj.io_Application: |
  hs = {}
  hs.status = "Progressing"
  hs.message = ""
  if obj.status ~= nil and obj.status.health ~= nil then
    hs.status = obj.status.health.status
    if obj.status.health.message ~= nil then hs.message = obj.status.health.message end
  end
  return hs
```

Bez něj se všechny Application vytvoří naráz. Nic se nerozbije, jen agent může chvíli hlásit nedostupné MCP servery.
