# 60 – Řízená porucha a ověření alertu (modul 3)

**Osoba:** Jakub (platforma, scénáře, web), Adam (runner) · **Aplikace:** `apps/chaos-check` · **Stav:** nasazeno 29. 11., K1, K2, K4 ověřeny v clusteru (`docs/results/chaos.md`)

**Cíl:** Na testovací službě vyvolat výpadek nástrojem pro chaos engineering. Ověřit, že se spustil očekávaný alert,
že se služba obnovila a že alert zase zmizel. Když alert nepřijde, je to nález: slepé místo v alertingu.

Proč: řízený výpadek je zkouška před výpadkem neřízeným. Proposal, „Volitelné rozšíření“.

## Nástroj

**Chaos Mesh** (CNCF, CRD `PodChaos`, `NetworkChaos`, `HTTPChaos`, `StressChaos`). Instalace přes ArgoCD v infra repu
(`platform/apps/chaos-mesh.yaml`, Helm chart `chaos-mesh`).

| Nastavení | Hodnota | Proč |
|---|---|---|
| `chaosDaemon.runtime` / `socketPath` | `containerd` / `/run/containerd/containerd.sock` | Talos používá containerd |
| `controllerManager.enableFilterNamespace` | `true` | Chaos jen v namespace s anotací `chaos-mesh.org/inject=enabled` |
| Namespace `chaos-mesh` | PSA `privileged` | chaos-daemon potřebuje privilegia |
| Dashboard, DNS server | vypnuté | ovládání jen přes chaos-check a Git |
| `webhook.certManager.enabled` | `true` | jinak Helm generuje certifikát při každém renderu a ArgoCD vidí stálý rozdíl |

Chart generuje i náhodné hodnoty, které nejdou vypnout (klientské certifikáty chaosd, anotace `rollme`).
Application je má v `ignoreDifferences` + `RespectIgnoreDifferences`, jinak by selfHeal restartoval pody.

**Na Talosu nefunguje `NetworkChaos`, `HTTPChaos` ani `IOChaos`** (ověřeno 29. 11.): Chaos Mesh nastavuje síťové
poruchy přes legacy iptables, Talos má jen nftables („unable to set ip tables chains“), IOChaos potřebuje FUSE.
Funguje `PodChaos` a `StressChaos`. Síťová porucha je proto běžná NetworkPolicy, kterou chaos-check vytvoří
a po trvání smaže (K2). Původní K3 (zpoždění) je vypuštěný.

## Testovací služba

Namespace `scn-chaos` (label `cluster-radar/scenario: "true"`, anotace `chaos-mesh.org/inject=enabled`):
podinfo z `scenarios/_base/podinfo`, `replicas: 1`, ServiceMonitor `release: kps`.

PrometheusRule `scn-chaos/chaos-alerts` (label `release: kps`):

| Alert | Výraz | `for` |
|---|---|---|
| `ClusterRadarChaosTargetDown` | `up{namespace="scn-chaos",service="podinfo"} == 0` nebo chybí (`absent(...)`) | 30s |

## Scénáře

Soubor `scenarios/K-chaos/scenarios.yaml` → ConfigMap `scn-chaos/chaos-scenarios`, chaos-check ji čte přes API (změna scénáře = commit, bez buildu).
Scénář = služba, typ poruchy, očekávaný alert, časový limit.

| ID | Porucha (Chaos Mesh) | Trvání | Očekávaný alert | Limit na alert | Očekávaný výsledek |
|---|---|---|---|---|---|
| K1 | `PodChaos` `pod-failure` na podinfo | 3 min | `ClusterRadarChaosTargetDown` | 3 min | pass |
| K2 | `NetworkPolicy` pustí na podinfo vše kromě namespace `monitoring` (vynucuje Cilium) | 3 min | `ClusterRadarChaosTargetDown` | 3 min | pass |
| K4 | `StressChaos` CPU 2 workery na 100 % | 3 min | `ClusterRadarChaosCpuSaturated` | 3 min | **fail: alert neexistuje** = ukázka slepého místa |

K4 je záměrně bez pravidla: modul má ukázat, že na saturaci CPU nikdo alert nemá. (Původně HTTPChaos, ale ten
potřebuje tproxy v podu a s Cilium je riskantní.)

## Průběh běhu

1. **Předkontrola:** target je `up`, žádný očekávaný alert nefiruje, pravidlo s názvem alertu existuje (`/api/v1/rules`).
   Chybí pravidlo → nález `alert_rule_present = fail`, porucha se přesto spustí (ukáže, že alert nepřijde).
2. **Porucha:** vytvoří Chaos CR s `duration` ze scénáře. Jen v `scn-chaos`.
2b. **Porucha působí?** Do 60 s stav `AllInjected` (u NetworkPolicy hned). Jinak běh končí chybou, ne slepým místem.
3. **Čekání na alert:** Alertmanager `GET /api/v2/alerts?filter=alertname="<alert>"` každých 10 s, do limitu.
4. **Obnova:** po konci poruchy čekat, až je target `up` a alert pryč (limit 5 min).
5. **Úklid:** smazat Chaos CR (i při chybě nebo timeoutu).

Paralelně běží nejvýš 1 scénář. Druhý start během běhu = HTTP 409.

## Výstup (spec 01)

`module: "chaos-check"`. Nálezy (`check`):

| check | pass | fail |
|---|---|---|
| `preflight_healthy` | target up, alert nefiruje | jinak (běh se nespustí) |
| `alert_rule_present` | pravidlo existuje | neexistuje |
| `alert_fired` | alert firing do limitu; evidence: čas od začátku poruchy | nepřišel do limitu |
| `service_recovered` | target up do 5 min po konci poruchy | ne |
| `alert_resolved` | alert zmizel do 5 min | ne |

Evidence: `source` `prometheus` / `alertmanager` / `k8s` (název Chaos CR, časy).

## Rozhraní

- HTTP (port 8080): `GET /api/v1/scenarios`, `POST /api/v1/run {"scenario": "K1"}` (asynchronně, vrátí `run_id`),
  `GET /api/v1/runs/{id}`, `GET /healthz`. Rozšíření (scénář v2 s `target`, `POST /api/v1/validate`,
  `GET /api/v1/nodes`, inline scénář v `run`, NodeFailure) viz spec 61 a `apps/chaos-check/README.md`.
- Proměnné: `PROMETHEUS_URL`, `ALERTMANAGER_URL` (`http://kps-kube-prometheus-stack-alertmanager.monitoring:9093`),
  `SCENARIOS_FILE`.
- Web (spec 50): stránka **Řízená porucha** v sekci Moduly. Seznam scénářů, tlačítko Spustit, časová osa běhu
  (porucha → alert → obnova), historie.

## Bezpečnost

- Jediný modul, který v clusteru něco mění. RBAC: původně Role jen v `scn-chaos`, od spec 61 ClusterRole v chartu
  (`components.chaosCheck.clusterRules`); povolené namespace hlídá kód. Ostatní jen čtení přes Prometheus a Alertmanager.
- Spouští ho jen člověk (web nebo API). Agent ho volat nesmí.
- Chaos Mesh filtr namespace: porucha mimo `scn-chaos` nejde vytvořit.

## Testy

| Test | Očekávání |
|---|---|
| K1–K3 na clusteru | `alert_fired` pass do 3 min, `service_recovered` a `alert_resolved` pass |
| K4 | `alert_rule_present` fail, `alert_fired` fail, obnova pass |
| Druhý start během běhu | 409 |
| Unit: vyhodnocení časové osy z mock odpovědí Alertmanageru | pass/fail podle limitu |

## Úkoly

- [x] Infra: Chaos Mesh přes ArgoCD (infra repo `platform/apps/chaos-mesh.yaml`), PSA, filtr namespace
- [x] `scenarios/K-chaos`: namespace, podinfo, PrometheusRule, scenarios.yaml, Role
- [x] `apps/chaos-check`: runner, HTTP API, Dockerfile, README, unit testy (8)
- [x] Chart: komponenta `chaosCheck`
- [x] Web: stránka Řízená porucha (backend proxy na chaos-check, demo simulace)
- [x] Ověření K1 a K4 na clusteru (`docs/results/chaos.md`)
- [x] NetworkChaos na Talosu nefunguje (29. 11.): K2 přepracován na NetworkPolicy, K3 vypuštěn
- [x] Ověření nového K2 na clusteru (alert za 80 s)
