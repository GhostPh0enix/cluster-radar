# Jak nasadit Cluster Radar do jakéhokoli Kubernetes clusteru

Pro správce, který má vlastní cluster a chce Cluster Radar vyzkoušet zhruba za 30 minut. Návod nepočítá s infra
repem projektu (`metacentrum-cloud-repo`). Postup pro projektový cluster je v [`nasazeni.md`](nasazeni.md).

## 1. Co dostanete

Tři moduly v namespace `cluster-radar`: **cert-check** (TLS hosty z Ingress a Gateway API: Secret, platnost, DNS,
TLS, HTTP, alert na vypršení), **scrape-check** (proč Prometheus nesbírá metriky ze Service) a **chaos-check**
(řízená porucha přes Chaos Mesh a ověření, že přišel alert). K tomu web (`web-backend`) a dva Kagent agenti
v namespace `kagent` (`scrape-investigator`, `radar`), kteří umí v clusteru jen číst a příčinu vysvětlí česky.

## 2. Požadavky

- Kubernetes: ověřeno na 1.37 (Talos). Chart používá jen stabilní API (`apps/v1`, `rbac.authorization.k8s.io/v1`,
  `gateway.networking.k8s.io/v1` pro volitelnou HTTPRoute).
- `kubectl`, `helm` 3+, `git`. Image jsou veřejné v `registry.gitlab.com/gh0stph0enix/cluster-radar/<app>`.
- Při nejasnostech nechte namespace `cluster-radar` a `kagent`. Na tato jména jsou napevno navázané URL v agentech a ve webu
  (úpravy viz 3.4).

| Komponenta | Povinná? | Co bez ní nefunguje |
|---|---|---|
| **kube-prometheus-stack** (Prometheus Operator, Alertmanager, kube-state-metrics) | ano | Chart vytváří `ServiceMonitor` a `PrometheusRule`, bez CRD `helm install` selže. Bez Promethea nefunguje modul 2, CC6 `alert_present` ani chaos-check (předkontrola, alert). **Label, podle kterého Prometheus vybírá monitory a pravidla (`release: <jméno release>`), musí sedět s `global.prometheusLabels`.** |
| kube-state-metrics | ano (součást kps) | Pravidla typu „Deployment nemá dostupné repliky“ (`kube_deployment_status_replicas_available`, jako `PrazirnaServiceDown` v demu). |
| **Kagent 0.10.x** (CRD `kagent.dev/v1alpha2`) + Anthropic API klíč | ano pro agenty | Bez Kagentu nejsou agenti (chat, „Proč?“, návrhy testů). Moduly 1–3 a web běží i tak. Kagent 1.x má jiné CRD a s `agent/` nefunguje. |
| StorageClass (výchozí nebo zadaná) | ano pro web | PVC `web-backend-data` (1 Gi, RWO, SQLite) zůstane Pending a web nenastartuje. |
| Cilium + Hubble Relay | ne | Agent nemá síťové důkazy (`hubble_flows`, `hubble_drops`) a nerozliší `network_policy_drop`, `kyverno_policy` a `scrape_timeout`. hubble-mcp i tak naběhne (`/healthz` relay nevolá), agent se nerozbije. |
| Chaos Mesh | ne (modul 3) | Nefungují poruchy `PodChaos`, `StressChaos` a `NodeFailure`. `NetworkPolicy` porucha funguje (potřebuje CNI, které NetworkPolicy vynucuje). Nutné: `controllerManager.enableFilterNamespace=true` a anotace `chaos-mesh.org/inject=enabled` na cílovém namespace. |
| Gateway API nebo Ingress controller + cert-manager | ne | Web jen přes `port-forward`. Chart umí jen HTTPRoute (`web.httpRoute`), Ingress pro web si musíte napsat sami. cert-check bez CRD Gateway API kontroluje jen Ingressy. |
| Kyverno 1.20+ | ne | Jen scénář S08 a `payments` v demu (`GeneratingPolicy`). |

### Chybějící komponenty rychle (verze ověřené v projektu)

```bash
# kube-prometheus-stack: s release "kps" v namespace "monitoring" sedí výchozí hodnoty chartu i agentů
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install kps prometheus-community/kube-prometheus-stack --version 93.9.0 -n monitoring --create-namespace

# Kagent 0.10.0 (Secret musí existovat dřív než Kagent)
kubectl create namespace kagent
kubectl -n kagent create secret generic kagent-anthropic --from-literal ANTHROPIC_API_KEY=sk-ant-...
helm install kagent-crds oci://ghcr.io/kagent-dev/kagent/helm/kagent-crds --version 0.10.0 -n kagent
helm install kagent oci://ghcr.io/kagent-dev/kagent/helm/kagent --version 0.10.0 -n kagent \
  --set providers.default=anthropic \
  --set providers.anthropic.apiKeySecretRef=kagent-anthropic \
  --set providers.anthropic.apiKeySecretKey=ANTHROPIC_API_KEY

# Chaos Mesh (volitelné). chaos-daemon běží privilegovaně (PSA privileged).
# socketPath podle distribuce, např. k3s: /run/k3s/containerd/containerd.sock
kubectl create namespace chaos-mesh
kubectl label namespace chaos-mesh pod-security.kubernetes.io/enforce=privileged
helm repo add chaos-mesh https://charts.chaos-mesh.org
helm install chaos-mesh chaos-mesh/chaos-mesh --version 2.8.8 -n chaos-mesh \
  --set controllerManager.enableFilterNamespace=true \
  --set chaosDaemon.runtime=containerd \
  --set chaosDaemon.socketPath=/run/containerd/containerd.sock \
  --set dashboard.create=false
```

Projektové hodnoty Kagentu a Chaos Mesh jsou v infra repu (`platform/values/kagent.yaml`, `platform/values/chaos-mesh.yaml`).

## 3. Instalace

### 3.0 Zjistěte svůj Prometheus

```bash
# jméno Prometheus CR a selektory monitorů a pravidel
kubectl get prometheus -A -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{"  SM: "}{.spec.serviceMonitorSelector}{"  rules: "}{.spec.ruleSelector}{"\n"}{end}'
kubectl -n monitoring get svc | grep -E 'prometheus|alertmanager'
```

Výstup `monitoring/kps-kube-prometheus-stack-prometheus  SM: {"matchLabels":{"release":"kps"}} ...` znamená, že výchozí
hodnoty platí: v 3.2 stačí případně `imageTag` a `storageClass` a prompty agentů (3.4) neměníte.

### 3.1 Tajné údaje (ručně, nikdy do Gitu)

```bash
kubectl create namespace cluster-radar
kubectl -n cluster-radar create secret generic web-basic-auth \
  --from-literal=username=admin --from-literal=password="$(openssl rand -base64 18)"
# kagent/kagent-anthropic už existuje z kapitoly 2 (klíč ANTHROPIC_API_KEY)
```

Bez `web-basic-auth` skončí web v `CreateContainerConfigError`.

### 3.2 Vlastní hodnoty (`moje-values.yaml`)

Přepište jen to, co se u vás liší od výchozích hodnot v [`deploy/chart/values.yaml`](../deploy/chart/values.yaml):

```yaml
global:
  imageTag: main                   # lépe 8znakové sha commitu z main (CI pushuje :<sha> i :main)
  prometheusLabels:
    release: kps                   # = matchLabels z serviceMonitorSelector a ruleSelector
components:
  certCheck:
    env:
      PROMETHEUS_URL: http://kps-kube-prometheus-stack-prometheus.monitoring:9090
  scrapeCheck:
    env:
      PROMETHEUS_URL: http://kps-kube-prometheus-stack-prometheus.monitoring:9090
      PROMETHEUS_CR: monitoring/kps-kube-prometheus-stack-prometheus   # <namespace>/<jméno Prometheus CR>
  chaosCheck:
    env:
      PROMETHEUS_URL: http://kps-kube-prometheus-stack-prometheus.monitoring:9090
      ALERTMANAGER_URL: http://kps-kube-prometheus-stack-alertmanager.monitoring:9093
      CHAOS_NAMESPACE: scn-chaos   # vždy povolený pro poruchy, i bez labelu: dejte testovací namespace
    # enabled: false               # bez modulu 3
  hubbleMcp:
    env:
      HUBBLE_RELAY: hubble-relay.kube-system.svc:80
  webBackend:
    persistence:
      storageClass: ""             # "" = výchozí StorageClass
```

Obecná jména Service, která Prometheus Operator vytváří vždy: `prometheus-operated.<ns>:9090`,
`alertmanager-operated.<ns>:9093`.

Images si můžete sestavit sami: `docker build -t <registry>/cert-check:<tag> apps/cert-check` (stejně `chaos-check`,
`hubble-mcp`, `scrape-check`, `web`) a nastavit `global.imageRegistry`, případně `global.imagePullSecrets`.

### 3.3a Helm přímo

Chart se instaluje dvakrát: jádro a web (objekty nemají prefix release, každá komponenta smí být zapnutá jen v jednom).

```bash
git clone https://github.com/GhostPh0enix/cluster-radar.git && cd cluster-radar

helm install cluster-radar deploy/chart -n cluster-radar -f moje-values.yaml

# web bez veřejné adresy (přístup přes port-forward)
helm install cluster-radar-web deploy/chart -n cluster-radar \
  -f moje-values.yaml -f deploy/chart/values-web.yaml --set web.httpRoute.enabled=false

kubectl -n cluster-radar wait --for=condition=Available deploy --all --timeout=300s
```

Web na vlastní doméně přes Gateway API: místo `--set web.httpRoute.enabled=false` nastavte
`web.httpRoute.hostname` a `web.httpRoute.parentRefs` (např. `[{name: moje-gw, namespace: gateway, sectionName: https}]`).
`values-web.yaml` obsahuje projektové `radar.gphoenix.eu` a Gateway `radar`, ty u vás nefungují.

### 3.3b Přes ArgoCD

1. Udělejte fork nebo mirror repa a v `argocd/root.yaml` a `argocd/apps/*.yaml` změňte `repoURL`:
   ```bash
   sed -i 's#https://gitlab.com/Gh0stPh0enix/cluster-radar.git#https://git.example.com/vy/cluster-radar.git#' \
     argocd/root.yaml argocd/apps/*.yaml
   ```
2. Smažte `argocd/apps/cluster-radar-demo.yaml` a `argocd/apps/cluster-radar-scenarios.yaml`. Závisí na projektové
   doméně, Gateway `radar` a `sslip.io` hostech. Demo jde nasadit ručně (kapitola 4).
3. Hodnoty z 3.2 zapište do `deploy/chart/values.yaml`, nebo jako další soubor do `helm.valueFiles` v
   `argocd/apps/cluster-radar.yaml` a `cluster-radar-web.yaml`. V `values-web.yaml` opravte `web.httpRoute`.
4. Úpravy agentů z 3.4 udělejte v Gitu.
5. Volitelně health check pro `argoproj.io/Application` v `argocd-cm` ([`argocd/README.md`](../argocd/README.md)). Bez něj
   sync waves mezi Application nefungují, vše se vytvoří naráz a agent chvíli hlásí nedostupné MCP servery.
6. Secrety z 3.1, pak `kubectl apply -f argocd/root.yaml`.

Aplikace mají `selfHeal`: ruční `kubectl apply/patch` ArgoCD vrátí, změny dělejte přes Git.
`cluster-radar-agent` má `CreateNamespace=false`, namespace `kagent` musí vytvořit instalace Kagentu.

### 3.4 Agenti (`agent/`)

Při jiném Prometheu než `kps` v `monitoring` upravte prompty. Adresa Promethea je v textu napevno, agent ji posílá
nástroji v parametru `prometheus_url`:

```bash
sed -i 's#kps-kube-prometheus-stack-prometheus.monitoring.svc:9090#prometheus-operated.monitoring.svc:9090#g; s#release: kps#release: <váš label>#g' \
  agent/agent.yaml agent/radar.yaml
# Prometheus v jiném namespace: v obou souborech ještě "src_namespace monitoring" (krok Síť)
```

**Na pořadí záleží.** Nedostupný RemoteMCPServer shodí celý běh agenta („failed to init MCP session“). Proto nejdřív
nástroje a moduly, agenti až nakonec. `kubectl apply -f agent/` nepoužívejte, `agent.yaml` by šel první.

```bash
kubectl apply -f agent/modelconfig.yaml -f agent/kagent-tools-ro.yaml -f agent/mcp-servers.yaml
kubectl -n kagent rollout status deploy/kagent-tools-ro
kubectl -n cluster-radar wait --for=condition=Available deploy/cert-check deploy/scrape-check deploy/hubble-mcp --timeout=300s
kubectl apply -f agent/agent.yaml -f agent/radar.yaml
```

| Soubor | Co |
|---|---|
| `modelconfig.yaml` | ModelConfig `haiku` (`claude-haiku-5-5`) a `sonnet` (`claude-sonnet-5-5`), klíč ze Secretu `kagent-anthropic` |
| `kagent-tools-ro.yaml` | Druhá instance kagent-tools s RBAC jen pro čtení (bez `secrets`, bez `pods/exec`) + RemoteMCPServer |
| `mcp-servers.yaml` | RemoteMCPServer `scrape-check`, `hubble-mcp`, `cert-check` (URL `*.cluster-radar.svc:8080/mcp`) |
| `agent.yaml` | `scrape-investigator` (metriky; potřebuje `kagent-tools-ro`, `scrape-check`, `hubble-mcp`) |
| `radar.yaml` | `radar` (chat na webu; navíc potřebuje `cert-check`) |

Výchozí model je Haiku. Pro lepší výsledky změňte `declarative.modelConfig` na `sonnet` (v Gitu, pokud používáte ArgoCD).

## 4. Jak se to naplní daty

| Modul | Co udělat |
|---|---|
| Certifikáty | Web → **Certifikáty** → **Nalezeno v clusteru** (hosty z Ingress a Gateway) → **Přidat vybrané** / **Přidat vše**, nebo doménu ručně. Pak **Spustit**. cert-check sám kontroluje celý cluster každých `CERT_CHECK_INTERVAL_S` (3600 s), metriky a alerty `ClusterRadarCertExpiring*` jsou v chartu. |
| Metriky | Web → **Metriky** → **Služby** → `namespace/service` na řádek → **Zkontrolovat**. U služby, která se nesbírá, „Zeptat se“ nebo „Proč?“ pošle dotaz agentovi. |
| Porucha | Na namespace, kde smí vzniknout porucha, label a anotaci (viz níže). Testy jsou v ConfigMapách, nebo je navrhne agent: **Porucha** → **Nový test** → „otestuj, jestli si všimneme, když spadne frontend“. Web před spuštěním vždy validuje a chce potvrzení. |

```bash
kubectl label ns moje-aplikace cluster-radar/chaos=allowed
kubectl annotate ns moje-aplikace chaos-mesh.org/inject=enabled   # jen pro Chaos Mesh poruchy
# Volitelně vestavěné testy K1, K2, K4 s testovací službou podinfo (namespace scn-chaos, potřebuje label release: kps).
# Bez nich je seznam testů prázdný a testy navrhne agent nebo je přidáte ConfigMapou (níže).
kubectl apply -k scenarios/K-chaos
```

Vlastní testy: ConfigMap s labelem `cluster-radar/chaos-scenarios=true` a klíčem `scenarios.yaml` (schéma v2,
[`apps/chaos-check/README.md`](../apps/chaos-check/README.md)) v povoleném namespace:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: radar-chaos-scenarios
  namespace: moje-aplikace
  labels:
    cluster-radar/chaos-scenarios: "true"
data:
  scenarios.yaml: |
    scenarios:
      - id: M1
        title: Výpadek frontend
        kind: PodChaos
        duration: 2m
        target: {namespace: moje-aplikace, services: [frontend]}
        spec: {action: pod-failure, mode: all}
        expected_alert: ServiceDown
        expected_alert_labels: {namespace: moje-aplikace, service: frontend}
        alert_timeout_s: 180
        recovery_timeout_s: 300
        expected_result: pass
```

Řízená porucha ověřuje alert, takže pravidlo musí existovat (jinak je výsledek „slepé místo“). Příklad podle
`PrazirnaServiceDown` ([`scenarios/demo/chaos/alerts.yaml`](../scenarios/demo/chaos/alerts.yaml)):

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: moje-aplikace-alerts
  namespace: moje-aplikace
  labels:
    release: kps                     # váš label z 3.0
spec:
  groups:
    - name: moje-aplikace
      rules:
        - alert: ServiceDown
          expr: |
            max by (namespace, service) (
              label_replace(kube_deployment_status_replicas_available{namespace="moje-aplikace"},
                "service", "$1", "deployment", "(.+)")
            ) == 0
            or
            max by (namespace, service, pod) (up{namespace="moje-aplikace"}) == 0
          for: 30s
          labels:
            severity: warning
```

Pravidlo předpokládá, že Deployment se jmenuje stejně jako Service. `NodeFailure` potřebuje aspoň 3 Ready workery
(po vyřazení jednoho musí zůstat 2).

**Volitelně ukázková data:**

- Demo e-shop Pražírna ([`scenarios/demo`](../scenarios/demo/README.md)): bez `certs/` a `grafana/`, které jsou vázané na
  projektovou doménu a Gateway. `payments` potřebuje Kyverno.
  ```bash
  for ns in shop orders checkout search notifications payments; do kubectl apply -k scenarios/demo/services/$ns; done
  kubectl apply -k scenarios/demo/chaos
  ```
- Měřicí scénáře S00–S10 ([`scenarios/README.md`](../scenarios/README.md)): jednotlivě `kubectl apply -k scenarios/S07-networkpolicy-drop`.
  `scenarios/C-cert-check` jen s Gateway `radar` a `sslip.io` hostem projektu. S07 a S08 potřebují Cilium, S08 Kyverno.
  Měření pak přes web (**Scénáře** → Měření agenta) nebo `scenarios/measure.py`. Sada `test` slouží jen k měření, agenta na ní neladíme.

Všechny scénáře a demo mají ve ServiceMonitorech a PrometheusRule napevno `release: kps`.

## 5. Ověření

```bash
kubectl -n cluster-radar get pods                       # všechny Running, READY 1/1
kubectl -n cluster-radar get pvc                        # web-backend-data Bound
kubectl -n kagent get remotemcpserver,agent,modelconfig
kubectl -n kagent wait --for=condition=Accepted remotemcpserver --all --timeout=120s
kubectl -n kagent wait --for=condition=Ready agent --all --timeout=300s
kubectl auth can-i get secrets --as=system:serviceaccount:kagent:kagent-tools-ro -A   # musí být "no"

kubectl -n cluster-radar port-forward svc/web-backend 8080:8080 &
curl -s localhost:8080/healthz                          # {"status":"ok"}
curl -s -u admin:<heslo> localhost:8080/api/status      # cert_check, agent, radar, scrape_check, chaos_check: true
```

Prometheus musí sbírat `cert-check` (Status → Targets, `serviceMonitor/cluster-radar/cert-check`). Pak otevřete
http://localhost:8080 a na stránce **Agent** se zeptejte např. „Proč nechodí metriky ze služby X v namespace Y?“
(první odpověď trvá desítky sekund).

## 6. Časté problémy

| Příznak | Příčina a řešení |
|---|---|
| ServiceMonitor nebo PrometheusRule Prometheus ignoruje, CC6 `alert_present` fail | `global.prometheusLabels` neodpovídá `serviceMonitorSelector` / `ruleSelector` (výchozí `release: kps`). |
| Agent nebo moduly hlásí chybu spojení na Prometheus | Jiné jméno Service: u kps je to `<release>-kube-prometheus-stack-prometheus` (ne `kps-prometheus`). Opravit env v chartu i `prometheus_url` v `agent/*.yaml`. |
| Agent neodpovídá, v logu „failed to init MCP session“ | Některý RemoteMCPServer je nedostupný. `radar` potřebuje `cert-check`, oba agenti `scrape-check`, `hubble-mcp`, `kagent-tools-ro`. Ověřit pody, pak Agent znovu aplikovat. |
| Agent nemá žádné `k8s_*` nástroje | Na `kagent-tools-ro` někdo přidal `--read-only`. V kagent-tools 0.2.1 i 0.3.1 odebere všechny `k8s_*` nástroje. Čtení hlídá RBAC. |
| `prometheus_query_tool` volá `localhost:9090` | kagent-tools 0.2.1 nečte `PROMETHEUS_URL` z env. Adresa musí být v promptu (3.4). |
| Model vrací 400 „temperature is deprecated“ | Claude 5.x odmítá `temperature`, v ModelConfig ho nenastavujte. |
| Nový image s tagem `main` se neprojevil | Deployment se nezmění, nový build stáhne až nový pod: `kubectl -n cluster-radar delete pod -l app.kubernetes.io/name=<komponenta>`. Lépe `global.imageTag` = sha. |
| Porucha „neprojevila se“ (`chaos_injected` fail) | Namespace bez anotace `chaos-mesh.org/inject=enabled`, nebo chybný `chaosDaemon.socketPath`. |
| `NetworkChaos` / `HTTPChaos` | chaos-check je nepoužívá. Na Talosu nefungují (Chaos Mesh potřebuje legacy iptables, Talos má nftables). Síťový výpadek = porucha `NetworkPolicy`. |
| Seznam testů na stránce Porucha končí chybou | Chybí ConfigMap `chaos-scenarios` v `CHAOS_NAMESPACE` (`kubectl apply -k scenarios/K-chaos`, nebo vlastní s `scenarios: []`). |
| cert-check: TLS nebo HTTP fail u hostu, který zvenku funguje | cert-check se připojuje na veřejnou adresu hostu zevnitř clusteru. Potřebuje DNS a egress na :443 (hairpin přes LB). Při NetworkPolicy default-deny povolit egress z `cert-check` a provoz z `web-backend`. |
| Envoy Gateway host s vypršelým certifikátem vůbec neodpovídá | Gateway vypršelý certifikát odmítne (listener `ResolvedRefs=False`). Proto u něj selže i TLS a HTTP. |
| Web `CreateContainerConfigError` / PVC Pending | Chybí Secret `web-basic-auth` / StorageClass. |

## 7. Bezpečnost

- Agenti mají jen čtecí RBAC (`kagent-tools-ro`: get/list/watch, bez `secrets` a `pods/exec`) a whitelist nástrojů
  v `agent/*.yaml`. Vestavěná instance `kagent-tools` z chartu Kagent má cluster-admin. Agenti ji nepoužívají,
  doporučujeme ji vypnout nebo omezit.
- Agentovi ani do LLM nejdou Secrety. cert-check čte ze Secretu jen `tls.crt` a do MCP vrací jen veřejná data certifikátu.
- Zapisuje jen chaos-check, a to jen na pokyn člověka z webu (validace + potvrzení). Agent test jen navrhne.
  Porucha jen v namespace s labelem `cluster-radar/chaos=allowed` nebo v `CHAOS_NAMESPACE`. Nikdy `kube-*`, `monitoring`,
  `cluster-radar`, `kagent`, `argocd`, `chaos-mesh`, nikdy control-plane node, 1–5 služeb, 30 s–5 min. Hlídá to kód,
  ClusterRole chaos-check je cluster-wide. Druhá pojistka je `enableFilterNamespace` v Chaos Mesh.
- Web je za HTTP Basic (Secret `web-basic-auth`), bez něj API vrací 503. Veřejně ho vystavujte jen přes TLS.
- Tajné údaje (`kagent-anthropic`, `web-basic-auth`) vytvářejte ručně, nikdy do Gitu. Na API klíči nastavte v Anthropic
  Console limit útraty.
