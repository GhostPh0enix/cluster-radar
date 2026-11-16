# 31 – Scénáře poruch a měření

**Osoba:** Jana (scénáře) · Jana + Adam (měření) · **Adresář:** `scenarios/`

**Cíl:** 11 scénářů se známou příčinou. Sada `dev` slouží k ladění agenta. Sada `test` jen k měření.

## Struktura

```
scenarios/
  kustomization.yaml            # zahrne všechny scénáře (pro ArgoCD)
  _base/podinfo/                # Deployment, Service, ServiceMonitor
  S07-networkpolicy-drop/
    kustomization.yaml          # _base + patch, namespace scn-07
    networkpolicy.yaml
    expected.yaml
```

**Základ `_base/podinfo`:** image `ghcr.io/stefanprodan/podinfo` (připni konkrétní tag), Service s portem `http` 9898, label `app: podinfo`. ServiceMonitor: label `release: kps`, `port: http`, `path: /metrics`, `scrapeTimeout: 10s`.

**`expected.yaml`:**

```yaml
id: S07
set: dev
question: "Ze služby podinfo v namespace scn-07 nechodí metriky. Proč?"
root_cause: network_policy_drop
scrape_check_first_fail: SC7
```

## Scénáře

| ID | Sada | Porucha (změna proti `_base`) | `root_cause` |
|---|---|---|---|
| S00 | dev | Žádná | `no_problem` |
| S01 | dev | ServiceMonitor chybí | `no_scrape_config` |
| S02 | dev | Selector monitoru `app: pod-info` | `monitor_selector_mismatch` |
| S03 | test | Monitor `port: metrics`, Service má jen `http` | `monitor_port_mismatch` |
| S04 | test | Monitor bez labelu `release: kps` | `monitor_not_selected_by_prometheus` |
| S05 | dev | Monitor `path: /metric` | `wrong_metrics_path` |
| S06 | test | Service a monitor míří na port 9797. Podinfo běží bez `--port-metrics`. | `app_not_exposing_metrics` |
| S07 | dev | NetworkPolicy zakáže ingress z ns `monitoring` na 9898 | `network_policy_drop` |
| S08 | test | Kyverno ClusterPolicy (generate) vytvoří default-deny NetworkPolicy v ns s labelem `cr-scenario: s08` | `kyverno_policy` |
| S09 | dev | `/metrics` odpovídá pomaleji než `scrapeTimeout`. Způsob vyber sama (např. zpoždění v podinfo nebo proxy sidecar). | `scrape_timeout` |
| S10 | dev | Selector Service `app: podinfo-v2` | `no_endpoints` |

**Ověření scénáře:** výsledek porovnávače odpovídá tabulce ve spec 30. U S07 a S08 Hubble ukazuje DROPPED. U S09 Hubble ukazuje FORWARDED.

## Měření

| Položka | Hodnota |
|---|---|
| Model | Sonnet (ladění na sadě `dev` s Haiku kvůli rozpočtu) |
| Počet běhů | Každý scénář sady `test` 3× |
| Vstup | `question` z `expected.yaml`, beze změny |
| Výstup | `docs/results/measurement.csv` |

Sloupce CSV: `scenario, run, model, expected, root_cause, correct, confidence, duration_s, tool_calls, input_tokens, output_tokens, cost_usd`

**Metriky:** počet správných `root_cause`, počet falešných nálezů (špatná příčina s `confidence: high`), průměrný čas, průměrná cena.

Porovnání s postupem bez agenta se neměří. Jen se popíše v prezentaci.

## Úkoly

- [ ] `_base/podinfo`
- [ ] S00–S10 včetně `expected.yaml`
- [ ] Ověření každého scénáře (porovnávač + Hubble)
- [ ] Skript `scenarios/measure.py` (spustí otázky, zapíše CSV)
- [ ] Měření na sadě `test`
