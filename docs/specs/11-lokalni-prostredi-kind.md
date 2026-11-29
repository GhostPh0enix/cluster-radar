# 11 – Lokální prostředí kind

**Stav (29. 11. 2026): nerealizováno, nahrazeno.** Vývoj a testy běží bez clusteru (fixtures `scenarios/fixtures`, demo režim webu,
mock API v testech), integrace přímo v cloud clusteru (spec 10). Úkoly níže zůstávají jako možné rozšíření.


**Osoba:** Jakub · **Termín:** 18. 11. (blokuje všechny)

**Cíl:** Jeden příkaz vytvoří lokální cluster, který se chová jako cloud cluster v bodech důležitých pro vývoj.

## Příkazy

```
hack/kind/up.sh [--with-kagent] [--with-loki]
hack/kind/down.sh
```

## Obsah clusteru

| Komponenta | Povinné | Poznámka |
|---|---|---|
| kind, 1 control plane + 2 worker, `disableDefaultCNI: true` | ano | Název clusteru `cluster-radar` |
| Cilium + Hubble Relay | ano | Bez Cilia nefungují scénáře S07, S08 a Hubble MCP |
| Gateway API CRD + stejná implementace jako v cloudu | ano | Pro modul 1 |
| kube-prometheus-stack, release `kps`, namespace `monitoring` | ano | Stejné selektory jako v cloudu |
| Kyverno | ano | Pro scénář S08 |
| Kagent | `--with-kagent` | Potřebuje Secret s API klíčem. Skript ho vytvoří z `$ANTHROPIC_API_KEY`. |
| Loki + Alloy | `--with-loki` | Jen pro logy v modulu 2 |

Helm values pro kind leží v `hack/kind/values/`.

## Požadavky na počítač

Docker, kind, kubectl, helm, cilium CLI, hubble CLI. Volná RAM min. 8 GB (bez Loki).

## Hotovo, když

- [ ] `up.sh` doběhne bez chyby na čistém počítači (ověří jeden další člen týmu)
- [ ] `cilium status` OK
- [ ] `hubble observe --last 10` vrací flows
- [ ] Prometheus UI (port-forward) ukazuje targety kps
- [ ] README v `hack/kind/` popisuje port-forward na Prometheus, Grafanu, Hubble Relay
