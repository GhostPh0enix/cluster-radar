# 40 – Agent

**Osoba:** Adam · **Adresář:** `agent/`

**Cíl:** Kagent agent `scrape-investigator`. Z volného dotazu najde příčinu, proč ze služby nechodí metriky. V clusteru nic nemění.

## Zdroje v `agent/`

| Soubor | Obsah |
|---|---|
| `modelconfig.yaml` | ModelConfig `sonnet` (`claude-sonnet-5-5`), `haiku` (`claude-haiku-5-5`). Secret `kagent-anthropic`. |
| `agent.yaml` | Agent `scrape-investigator`, namespace `kagent` |
| `kagent-tools-ro.yaml` | Instance kagent-tools jen pro čtení + RemoteMCPServer `kagent-tools-ro` |
| `mcp-servers.yaml` | RemoteMCPServer `scrape-check` a `hubble-mcp` |
| `TOOLS.md` | Přesné názvy povolených nástrojů z nainstalované verze Kagentu |

**Verze:** Kagent v0.10.x, API `kagent.dev/v1alpha2` (rozhodnutí 22. 11.).

## Nástroje (whitelist)

| Zdroj | Povolené |
|---|---|
| Kubernetes | get resources, describe, get YAML, pod logs, events |
| Prometheus | query (targets ne: bez filtru, příliš velký výstup) |
| scrape-check | `scrape_check` |
| hubble-mcp | `hubble_flows`, `hubble_drops` |
| Cilium | jen čtecí (validace politik, detail endpointu) – volitelné |
| Kyverno | přes Kubernetes get (`clusterpolicies`, `policies`, `policyreports`) |

**Zakázané:** cokoli s apply, create, patch, delete, scale, exec, install, upgrade, rollout, toggle. Grafana nástroje se nepoužijí.

**RBAC:** Zjisti, pod jakou ServiceAccount běží kagent-tools. Pokud má zápis, nasaď druhou instanci `kagent-tools-ro` se ServiceAccount jen pro čtení (bez `secrets`).

## Postup v system promptu

1. Z dotazu urči namespace a Service. Pokud nejsou jisté, polož jednu otázku a skonči.
2. Zavolej `scrape_check`. Výsledek je vodítko, ne závěr.
3. **Konfigurace:** Existuje monitor? Odpovídá selector, port, label `release`? Pokud ne, zjisti proč (chybí, překlep, Kyverno).
4. **Prometheus:** Existuje target (`up`)? Je down? `scrape_duration_seconds`? Existují série? (`lastError` dá až `scrape_check`, `prometheus_targets_tool` vrací celý cluster a přeteče kontext.)
5. **Síť** (target down nebo chybí): `hubble_flows` z Promethea na pod:port za 5 min.
   - Žádné flows → Prometheus provoz nezkouší. Vrať se ke kroku 3.
   - DROPPED → najdi NetworkPolicy nebo CiliumNetworkPolicy. Zkontroluj labely `generate.kyverno.io/*` (politiku vytvořilo Kyverno).
   - FORWARDED + chyba → strana aplikace: port, cesta, logy podu, doba odpovědi.
6. Vrať odpověď: 3–5 vět česky + diagnóza JSON (spec 01) jako poslední blok.

## Pravidla v system promptu

- Max. 20 volání nástrojů.
- `network_policy_drop` a `kyverno_policy` jen s důkazem z Hubble.
- Hypotéza bez ověření → `confidence: low`.
- Nikdy nečti Secrety.

## Rozpočet

Limit klíče je 100 USD. Ladění s Haiku. Sonnet jen na měření (spec 31) a demo. U každého běhu zapiš tokeny.

## Hotovo, když

- [x] ~~Agent běží lokálně na kind~~ nahrazeno: agent běží v cloud clusteru přes ArgoCD (spec 11 se nedělal, viz spec 11)
- [x] V `agent.yaml` není žádný zakázaný nástroj
- [x] Každá odpověď obsahuje platný JSON diagnózy
- [x] Sada `dev` se Sonnetem: správná `root_cause` v min. 6 ze 7 scénářů (29. 11.: **7/7**, `docs/results/dev-sonnet-2026-11-29.csv`)
- [x] Nástroj `scrape_check` zapojený, sada `test` 3×: **12/12** (`docs/results/measurement-with-scrape-check.csv`)
