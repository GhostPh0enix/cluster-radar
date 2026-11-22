# Nástroje agenta scrape-investigator

Zdroj názvů: kagent-tools v0.3.0 (verze v Kagent v1.0.x; `reference/tools-ecosystem.md` v docs v1) + spec 41 a 30. Nic nebylo ověřeno na živém clusteru.

## Povolené (whitelist v `agent.yaml`, AgentTemplate `spec.tools[].mcp.tools`)

| Server (RemoteMCPServer) | Nástroje |
|---|---|
| `kagent-tools-ro` | `k8s_get_resources`, `k8s_describe_resource`, `k8s_get_resource_yaml`, `k8s_get_pod_logs`, `k8s_get_events`, `prometheus_query_tool`, `prometheus_targets_tool` |
| `scrape-check` | `scrape_check` |
| `hubble-mcp` | `hubble_flows`, `hubble_drops` |

Kyverno: přes `k8s_get_resources` (`clusterpolicies`, `policies`, `policyreports`). Povoleno v ClusterRole `kagent-tools-ro`.

Cilium (volitelné) NENÍ zapnuto. `cilium_*` nástroje spouštějí `kubectl exec ... cilium-dbg` (potřebují `pods/exec`), což je zápisové oprávnění. Zapnutí = rozhodnutí uživatele.

## Zakázané

Vše s: apply, create, patch, delete, scale, exec, install, upgrade, rollout, toggle, label, annotate, remove, wait, generate. Konkrétně:

- k8s: `k8s_scale`, `k8s_patch_resource`, `k8s_patch_status`, `k8s_apply_manifest`, `k8s_delete_resource`, `k8s_check_service_connectivity` (spouští curl pod), `k8s_execute_command`, `k8s_rollout`, `k8s_label_resource`, `k8s_annotate_resource`, `k8s_remove_annotation`, `k8s_remove_label`, `k8s_create_resource`, `k8s_create_resource_from_url`
- cilium: `cilium_install_cilium`, `cilium_upgrade_cilium`, `cilium_uninstall_cilium`, `cilium_toggle_*`, `cilium_connect_*`, `cilium_disconnect_*`, `cilium_update_*`, `cilium_delete_*`, `cilium_manage_*`, `cilium_set_kv_store_key`, `cilium_flush_ipsec_state`
- balíky helm, istio, argo, utils (shell), kubescape: nepoužívat
- Grafana: nepoužívat
- `prometheus_query_range_tool`, `prometheus_label_names_tool`, `prometheus_promql_tool`: čtecí, ale mimo spec, nepovoleny

Druhá obrana: `kagent-tools-ro` běží s `--read-only` a RBAC jen get/list/watch bez `secrets`.

## Ověřit proti nainstalované verzi

- [ ] Verze Kagentu a CRD: `kubectl get crd | grep api.kagent.dev` (musí být v1alpha3: agents, agenttemplates, harnesses, modelconfigs, remotemcpservers)
- [ ] `kubectl -n kagent get deploy,svc,sa`
- [ ] Skutečné názvy nástrojů: `kubectl -n kagent get remotemcpserver kagent-tools-ro -o yaml` (v `status` jsou `discoveredTools`, pokud je verze vyplňuje)
- [ ] Stav agenta: `kubectl -n kagent get agent,agenttemplate,harness scrape-investigator -o yaml` (podmínky Ready, chyba o neexistujícím nástroji)
- [ ] Vestavěná instance: `kubectl -n kagent get clusterrole,clusterrolebinding | grep tools`; `kubectl get clusterrole <jméno> -o yaml` (zápis? `"*"`?)
- [ ] ServiceAccount vestavěných tools: `kubectl -n kagent get deploy kagent-tools -o jsonpath='{.spec.template.spec.serviceAccountName}'`
- [ ] Oprávnění ro instance: `kubectl auth can-i get secrets --as=system:serviceaccount:kagent:kagent-tools-ro -A` (musí být `no`), `... create pods/exec ...` (musí být `no`)
- [ ] `kubectl -n kagent get pod -l app.kubernetes.io/name=kagent-tools-ro` Running (image tag `0.3.0`, příznaky `--tools`, `--read-only`, `--port`, health `/health`)
- [ ] Skutečné URL a porty: `kubectl -n cluster-radar get svc` (názvy `scrape-check`, `hubble-mcp`, port 8080)
- [ ] Prometheus Service: `kubectl -n monitoring get svc` (URL v `PROMETHEUS_URL` v `kagent-tools-ro.yaml` a v `scrape-check`)
- [ ] Názvy tooly serverů `scrape_check`, `hubble_flows`, `hubble_drops` odpovídají implementaci (spec 30, 41)
