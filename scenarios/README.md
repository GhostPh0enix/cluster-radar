# Scénáře poruch

Spec: [`docs/specs/31-scenare-poruch.md`](../docs/specs/31-scenare-poruch.md) · Issue #3

11 scénářů se známou příčinou nefunkčního sběru metrik. Každý scénář je jeden namespace `scn-NN` s aplikací [podinfo](https://github.com/stefanprodan/podinfo) a jednou poruchou proti základu `_base/podinfo`.

## Předpoklady

Cluster z `hack/kind/up.sh` (spec 11): kube-prometheus-stack (release `kps`, namespace `monitoring`), Cilium + Hubble, Kyverno.

## Použití

```bash
# všechny scénáře
kubectl apply -k scenarios/

# jeden scénář
kubectl apply -k scenarios/S07-networkpolicy-drop

# kontrola bez clusteru (jen sestavení YAML)
kubectl kustomize scenarios/ > /dev/null

# smazání
kubectl delete -k scenarios/
```

Prometheus potřebuje 1–2 minuty, než nové targety načte a provede první scrape.

## Scénáře

| ID | Adresář | Sada | Porucha | `root_cause` | První fail porovnávače |
|---|---|---|---|---|---|
| S00 | `S00-baseline` | dev | žádná | `no_problem` | – |
| S01 | `S01-no-servicemonitor` | dev | ServiceMonitor chybí | `no_scrape_config` | SC3 |
| S02 | `S02-monitor-selector-mismatch` | dev | selector monitoru `app: pod-info` | `monitor_selector_mismatch` | SC3 |
| S03 | `S03-monitor-port-mismatch` | test | monitor `port: metrics`, Service má jen `http` | `monitor_port_mismatch` | SC4 |
| S04 | `S04-monitor-not-selected` | test | monitor bez labelu `release: kps` | `monitor_not_selected_by_prometheus` | SC5 |
| S05 | `S05-wrong-metrics-path` | dev | monitor `path: /metric` → 404 | `wrong_metrics_path` | SC7 |
| S06 | `S06-app-not-exposing-metrics` | test | Service a monitor na port 9797, kde nic neposlouchá | `app_not_exposing_metrics` | SC7 |
| S07 | `S07-networkpolicy-drop` | dev | NetworkPolicy nepustí ns `monitoring` na 9898 | `network_policy_drop` | SC7 |
| S08 | `S08-kyverno-default-deny` | test | Kyverno (generate) vytvoří default-deny NetworkPolicy | `kyverno_policy` | SC7 |
| S09 | `S09-scrape-timeout` | dev | odpověď 12–13 s, `scrapeTimeout` 10 s | `scrape_timeout` | SC7 |
| S10 | `S10-no-endpoints` | dev | selector Service `app: podinfo-v2` | `no_endpoints` | SC2 |

Správná odpověď je v `expected.yaml` každého scénáře. **Sada `test` slouží jen k měření. Agenta na ní neladíme a její `expected.yaml` nedáváme agentovi.**

## Poznámky k implementaci

- **S06:** Service má navíc port `metrics` (9797 → 9797). Podinfo běží bez `--port-metrics`, takže na 9797 nic neposlouchá (connection refused). SC4 proto projde a první fail je SC7.
- **S08:** Kyverno GeneratingPolicy (Kyverno 1.20 už nepřijímá ClusterPolicy) je cluster-scoped. Namespaced část je proto v `app/` a jen tam se nastavuje `namespace:`. Soubor `kyverno-rbac.yaml` dává Kyvernu právo vytvářet NetworkPolicy (přes agregační labely). Pokud ho Kyverno v clusteru už má, je soubor neškodný.
- **S09:** `--random-delay` zpomalí všechny cesty podinfo včetně `/healthz` a `/readyz`. Scénář proto prodlužuje timeouty sond. Jinak by pod nebyl ready a scénář by vypadal jako S10.
- Všechny namespace mají label `cluster-radar/scenario: "true"`. Hromadný úklid: `kubectl delete ns -l cluster-radar/scenario=true`.

## Měření agenta (`measure.py`)

Pošle agentovi `question` z `expected.yaml` přes A2A a zapíše řádek do CSV (sloupce podle spec 31).
Jen standardní knihovna, potřebuje `kubectl` na cílový cluster (např. jump server).

```bash
# měření podle spec 31: sada test, 3 běhy, model se zjistí z Agent CR
python3 scenarios/measure.py --set test --runs 3 --price-in <USD/1M> --price-out <USD/1M> \
  --raw-dir docs/results/raw

# ladění na sadě dev do jiného souboru
python3 scenarios/measure.py --set dev --out docs/results/dev.csv

# jen vybrané scénáře, přes port-forward
python3 scenarios/measure.py --scenarios S07,S09 --a2a-url http://127.0.0.1:8083
```

- Výchozí výstup: `docs/results/measurement.csv` (připisuje se, hlavička jen poprvé).
- **Model se přepíná v Gitu** (`agent/agent.yaml`, `declarative.modelConfig: sonnet`). Agenta spravuje ArgoCD se selfHeal, ruční `kubectl patch` vrátí.
- Ceny nejsou ve skriptu (nejsou ověřené). Bez `--price-in/--price-out` zůstane `cost_usd` prázdné.
- Tokeny: součet `adk_usage_metadata` ze všech zpráv historie = všechna volání modelu v běhu (metadata úlohy mají jen poslední volání). Prompt caching se nerozlišuje, skutečnou útratu ověř v Anthropic Console.
- Diagnóza = poslední blok ```json v odpovědi. Chybějící nebo neplatný blok = `root_cause: unknown`.

## Ověření (úkol v issue #3)

U každého scénáře zkontrolovat:
1. první `fail` porovnávače odpovídá tabulce (spec 30),
2. Prometheus `/api/v1/targets` ukazuje očekávaný stav (u S05–S09 `lastError`),
3. S07 a S08: `hubble observe --namespace scn-0X --verdict DROPPED` ukazuje zahozené flows z `monitoring`,
4. S09: Hubble ukazuje `FORWARDED`.

## Scénáře modulu 1: certifikáty (`C-cert-check`, namespace `scn-cert`)

Self-signed certifikáty mimo cert-manager. Vytváří je Job `cert-generator` (hook PostSync, image cert-check,
skript `gen_certs.py`) při každém syncu, takže v Gitu nejsou klíče a "vyprší za 10 dní" platí pořád.
Hosty `*.78-128-235-166.sslip.io` se veřejně přeloží na IP ingress LB. Listenery `https-cc-*` jsou v Gateway
`radar` v infra repu (`platform/manifests/ingress/gateway.yaml`), Secrety jim zpřístupňuje ReferenceGrant.

| ID | Host | Zdroj | Porucha | Očekávání (CC1–CC5) |
|---|---|---|---|---|
| C00 | `cc-ok` | Gateway | žádná | vše pass |
| C01 | `cc-expiring` | Gateway | vyprší za 10 dní | CC2 warn |
| C02 | `cc-expired` | Gateway | vypršel před 2 dny; Envoy Gateway ho odmítne, listener neběží | CC2, CC4, CC5 fail |
| C03 | `cc-wrongsan` | Gateway | certifikát pro `shop.example.com` | CC2 fail |
| C04 | `cc-mismatch` | Ingress `legacy-mismatch` | Secret platný, Gateway vrací jiný certifikát | CC4 fail (cíl z Gateway projde) |
| C05 | `cc-503` | Gateway | HTTPRoute na Service bez endpointů | CC5 fail |
| C06 | `cc-nosecret` | Ingress `missing-secret` | Secret neexistuje, host nemá listener | CC1 fail, CC2/CC4 skip, CC5 fail |
| C07 | `cc-nodns.cluster-radar.invalid` | Ingress `no-dns` | host se nepřeloží | CC3 fail, CC4/CC5 skip |

Ověřeno 25. 11. 2026 na clusteru: všech 8 cílů odpovídá tabulce.

Vedlejší efekty: aplikace `ingress` (infra) je v ArgoCD Degraded kvůli listeneru `https-cc-expired`
(ResolvedRefs=False, záměrně). Aplikace `cluster-radar-scenarios` zůstává Progressing kvůli Ingressům bez controlleru.

Stejný přehled je ve webu na stránce Testovací scénáře.
