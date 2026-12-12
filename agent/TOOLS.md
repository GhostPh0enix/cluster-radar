# Nástroje agenta scrape-investigator

Zdroj názvů: `tools/list` z image `ghcr.io/kagent-dev/kagent/tools:0.2.1` (verze z Kagent 0.10.0, ověřeno 22. 11.) + spec 41 a 30.

## Povolené (whitelist v `agent.yaml`)

| Server (RemoteMCPServer) | Nástroje |
|---|---|
| `kagent-tools-ro` | `k8s_get_resources`, `k8s_describe_resource`, `k8s_get_resource_yaml`, `k8s_get_pod_logs`, `k8s_get_events`, `prometheus_query_tool` (vždy s `prometheus_url`) |
| `scrape-check` | `scrape_check` |
| `hubble-mcp` | `hubble_flows`, `hubble_drops` |

Agent `radar` (`radar.yaml`, spec 42) má stejný whitelist a navíc `cert-check`: `cert_list_targets`, `cert_check_host`,
`cert_check_cluster` (spec 21, jen veřejná data certifikátu). Názvy podle spec 21, ověřit `tools/list` po nasazení.

Kyverno: přes `k8s_get_resources` (`clusterpolicies`, `policies`, `policyreports`). Povoleno v ClusterRole `kagent-tools-ro`.

Cilium (volitelné) NENÍ zapnuto. `cilium_*` nástroje spouštějí `kubectl exec ... cilium-dbg` (potřebují `pods/exec`), což je zápisové oprávnění. Zapnutí = rozhodnutí uživatele.

## Zakázané

Vše s: apply, create, patch, delete, scale, exec, install, upgrade, rollout, toggle, label, annotate, remove, wait, generate. Konkrétně:

- k8s: `k8s_scale`, `k8s_patch_resource`, `k8s_patch_status`, `k8s_apply_manifest`, `k8s_delete_resource`, `k8s_check_service_connectivity` (spouští curl pod), `k8s_execute_command`, `k8s_rollout`, `k8s_label_resource`, `k8s_annotate_resource`, `k8s_remove_annotation`, `k8s_remove_label`, `k8s_create_resource`, `k8s_create_resource_from_url`
- cilium: `cilium_install_cilium`, `cilium_upgrade_cilium`, `cilium_uninstall_cilium`, `cilium_toggle_*`, `cilium_connect_*`, `cilium_disconnect_*`, `cilium_update_*`, `cilium_delete_*`, `cilium_manage_*`, `cilium_set_kv_store_key`, `cilium_flush_ipsec_state`
- balíky helm, istio, argo, utils (shell), kubescape: nepoužívat
- Grafana: nepoužívat
- `prometheus_targets_tool`: nemá filtr, vrací všechny targety (4 MB, přeteče kontext modelu). Nepovolen.
- `prometheus_query_range_tool`, `prometheus_label_names_tool`, `prometheus_promql_tool`: čtecí, ale mimo spec, nepovoleny

Druhá obrana: RBAC `kagent-tools-ro` jen get/list/watch bez `secrets` a `pods/exec`. Příznak `--read-only` se nepoužívá, protože v 0.2.1 odebere i čtecí `k8s_*` nástroje.

## Ověřit proti nainstalované verzi

- [ ] Verze Kagentu a CRD: `kubectl get crd | grep kagent` (hledej `kagent.dev` = v1alpha2, nebo `api.kagent.dev` = v1alpha3)
- [ ] `kubectl -n kagent get deploy,svc,sa`
- [ ] Skutečné názvy nástrojů: `kubectl -n kagent get remotemcpserver kagent-tools-ro -o yaml` (v `status` jsou `discoveredTools`, pokud je verze vyplňuje)
- [ ] Totéž přes CLI: `kagent get tool` (případně `kagent get tools`), názvy musí přesně sedět na whitelist
- [ ] Stav agenta: `kubectl -n kagent get agent scrape-investigator -o yaml` (`Accepted`/`Ready` podmínky, chyba o neexistujícím toolName)
- [ ] Vestavěná instance: `kubectl -n kagent get clusterrole,clusterrolebinding | grep tools`; `kubectl get clusterrole <jméno> -o yaml` (zápis? `"*"`?)
- [ ] ServiceAccount vestavěných tools: `kubectl -n kagent get deploy kagent-tools -o jsonpath='{.spec.template.spec.serviceAccountName}'`
- [ ] Oprávnění ro instance: `kubectl auth can-i get secrets --as=system:serviceaccount:kagent:kagent-tools-ro -A` (musí být `no`), `... create pods/exec ...` (musí být `no`)
- [ ] `kubectl -n kagent get pod -l app.kubernetes.io/name=kagent-tools-ro` Running (image `0.2.1`)
- [ ] Skutečné URL a porty: `kubectl -n cluster-radar get svc` (názvy `scrape-check`, `hubble-mcp`, port 8080)
- [ ] Prometheus Service: `kubectl -n monitoring get svc` (URL v `PROMETHEUS_URL` v `kagent-tools-ro.yaml` a v `scrape-check`)
- [ ] Názvy tooly serverů `scrape_check`, `hubble_flows`, `hubble_drops` odpovídají implementaci (spec 30, 41)
