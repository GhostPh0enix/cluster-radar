# Stav projektu a zadání pro tým (29. 11. 2026)

Stav podle `main` k 25. 11. (commit `8757c0a`). Novější commity, které nejsou v `main`, tu chybí.

## Splňujeme proposal?

| Cíl z proposalu | Stav | Co chybí |
|---|---|---|
| 1 Kontrola certifikátů (platnost, služba cert používá) | **Hotovo.** cert-check CC1–CC5, 8 scénářů C00–C07 ověřeno v clusteru, PrometheusRule | Proposal slibuje i „ověří, že existuje alert na vypršení“. Teď alert jen dodáváme, nekontrolujeme. → **Anna, CC6** |
| 2 Kontrola sběru metrik (seznam služeb vs. stav v Prometheu) | **Chybí.** `apps/scrape-check` (spec 30) není v repu. Agent funguje i bez něj | Deterministická kontrola a vstup „seznam služeb“. → **Jana** |
| 3 AI agent hledá příčinu, nic nemění | **Hotovo.** Kagent + hubble-mcp, read-only RBAC, diagnóza s důkazem a jistotou | – |
| 4 Ověření přínosu: s agentem vs. bez agenta | **Napůl.** S agentem: Sonnet 12/12 na sadě test, 0 falešných nálezů, 21 s, 0,10 USD | Srovnání bez agenta (proposal ho slibuje jako kritérium úspěchu). → **Jana + Adam** |
| Grafické rozhraní (nálezy, důkaz, služba, jistota) | **Hotovo.** https://radar.gphoenix.eu | Stránka pro kontrolu sběru metrik (seznam služeb), až bude scrape-check. → **Jakub** |
| Volitelné: řízená porucha a ověření alertu | **Návrh** ve spec 60 | Celé. → **Jakub + Adam**, jen pokud zbude čas |

Úplné splnění proposalu blokuje hlavně **scrape-check**: bez něj chybí cíl 2 a srovnání v cíli 4.

## Co se změnilo od 23. 11. (heads up pro všechny)

- **Web** `apps/web` běží na https://radar.gphoenix.eu (jméno `admin`, heslo: `kubectl -n cluster-radar get secret web-basic-auth -o jsonpath='{.data.password}' | base64 -d`).
  Stránky: Přehled, Certifikáty, Diagnostika metrik (dotaz na agenta), Testovací scénáře, Nastavení.
- **Cert scénáře** `scenarios/C-cert-check` (namespace `scn-cert`): C00–C07, self-signed certifikáty mimo cert-manager,
  hosty `*.78-128-235-166.sslip.io`, listenery `https-cc-*` v Gateway `radar` (infra repo).
- **Měření spec 31** hotové: `docs/results/measurement.csv` + `docs/results/README.md`.
- **Pravidla připojování do MetaCentra** v `CLAUDE.md`: minimum spojení, žádné opakované pokusy (jinak nás blokuje anti-DDoS).
- **Commity:** autor = vlastník části, ostatní jako `Co-authored-by`.
- Známé „červené“ stavy v ArgoCD jsou záměrné: `ingress` Degraded (listener `cc-expired` s vypršeným certifikátem),
  `cluster-radar-scenarios` Progressing (Ingressy bez controlleru).

## Kdo potřebuje přístup do clusteru

**Nikdo kromě Jakuba.** Do clusteru (jump server) se dostane jen Jakub. Ostatní pracují přes GitLab (MR) a web
https://radar.gphoenix.eu (stejné heslo pro všechny, pošle Jakub).

| Potřebuju… | Jak |
|---|---|
| Nasadit změnu | MR do `main` → Jakub mergne → CI postaví image → ArgoCD nasadí |
| Změřit agenta | Web → Testovací scénáře → **Měření agenta**: sada, počet běhů, Spustit. Výsledek je tabulka a **CSV ke stažení** (sloupce jako `measurement.csv`). |
| Přepnout model agenta | MR s `declarative.modelConfig` v `agent/agent.yaml` (Jakub mergne). Web ukazuje model, který agent skutečně má. |
| Vyzkoušet cert-check | Web → Certifikáty → Spustit kontrolu |
| Data z clusteru pro vývoj | `scenarios/fixtures/` (snímek S00–S10 z 29. 11.). Nový snímek → Jakub |
| Logy, ladění v clusteru | Napsat Jakubovi, co potřebujete (jeden dotaz = jedno SSH spojení, viz `CLAUDE.md`) |

Měření z webu jde z API klíče projektu (rozpočet 100 USD). Sada dev s Haiku ~0,07 USD, se Sonnetem ~0,70 USD.
Web před spuštěním ukáže odhad ceny. Běží vždy jen jedno měření.

## Zadání podle lidí

Pořadí v každém bloku = priorita. Termín prezentace podle spec 00: **30. 11.** Pokud se posunul, upravte.

### Jana: scrape-check a srovnání bez agenta (nejvyšší priorita projektu)

Kde začít: `docs/specs/30-porovnavac-scrape.md`, `docs/specs/01-kontrakt-nalez.md`, scénáře `scenarios/S00–S10`,
**data z clusteru `scenarios/fixtures/`** (README tam popisuje, co je kde, a jednu chybu ve spec 30, SC8).

1. `apps/scrape-check`: kontroly SC1–SC8, CLI a MCP nástroj `scrape_check(namespace, service)`. Dockerfile, README.
   **Navíc HTTP `POST /api/v1/check {"namespace","service"}`** (doplněno do spec 30): volá ho web, stránka
   „Sběr metrik“ už je hotová a čeká jen na tvoji službu. Výstup = JSON běhu podle spec 01 (`findings` s `check` id ze spec 30).
   Vzor struktury: `apps/cert-check` (Python 3.12, uv, uid 10001).
2. Testy na S00–S10 podle tabulky ve spec 30 (první `fail` u každého scénáře). Bez clusteru: mock Kubernetes
   a Prometheus API, které vrací soubory z `scenarios/fixtures/Sxx/`.
3. **Baseline bez agenta:** pravidla „první fail → root_cause“ (např. SC2 → `no_endpoints`, SC3 → `no_scrape_config`
   nebo `monitor_selector_mismatch` podle `message`, SC5 → `monitor_not_selected_by_prometheus`, SC7 + `lastError`…).
   Na fixtures (sada `test` = S03, S04, S06, S08) zapsat do `docs/results/baseline.csv` ve stejných sloupcích jako
   `measurement.csv` (`model` = `baseline-rules`, tokeny a cena prázdné). Ověření na živém clusteru udělá Jakub po nasazení.
   Tím splníme kritérium úspěchu z proposalu („agent najde správnou příčinu ve více scénářích než postup bez agenta“).
   Očekávám, že baseline selže hlavně u S08 (Kyverno) a S09 (timeout vs. síť), to je argument pro agenta.
4. Až bude image v registry: Jakub/Adam zapnou `components.scrapeCheck.enabled` a tool v agentovi.

### Adam: agent

Kde začít: `agent/`, `docs/specs/40-agent.md`, `scenarios/measure.py`, `docs/results/`.

1. **DoD spec 40:** sada `dev` se Sonnetem (min. 6/7). MR s `declarative.modelConfig: sonnet` v `agent/agent.yaml`,
   po nasazení web → Testovací scénáře → Měření agenta → Sada dev, 1×. CSV uložit jako `docs/results/dev-sonnet.csv`.
   Pak MR zpět na `haiku`. Cena ~0,70 USD. Přístup do clusteru nepotřebuješ.
2. Až bude scrape-check: odkomentovat `scrape-check` v `agent/agent.yaml`, upravit prompt (začít porovnávačem),
   zopakovat měření sady `test` (3 běhy, z webu) → `docs/results/measurement-with-scrape-check.csv`.
3. Spec 41: odškrtnout hotové úkoly (hubble-mcp běží), doplnit README, pokud něco chybí.
4. Modul 3 (pokud zbude čas): runner `apps/chaos-check` podle spec 60.

### Anna: cert-check

Kde začít: `apps/cert-check`, `docs/specs/20-kontrola-certifikatu.md`, `scenarios/C-cert-check`, web stránky Certifikáty a Testovací scénáře.

1. **CC6 `alert_present`** (proposal: „ověří, že existuje alert na vypršení“): přes Prometheus `/api/v1/rules`
   zjistit, jestli existuje pravidlo nad `clusterradar_cert_not_after_timestamp_seconds` nebo nad jinou metrikou
   expirace (např. `x509_cert_not_after`). `pass` = existuje, `warn` = jen náš ClusterRadar alert, `fail` = žádné.
   Nejdřív doplnit tabulku do spec 20. Web zobrazí sloupec sám, když přibude v `checks`.
2. `targets[]` přímo z cert-check (spec 01 návrh). Web si je teď dopočítává sám (`apps/web/backend/src/radar_web/clients.py`, `add_targets`).
3. Projít cert scénáře C00–C07 na webu (Testovací scénáře → Certifikáty → Ukázat řešení) a ve `scenarios/README.md`.
   Pozor: C02 (vypršený certifikát) Envoy Gateway odmítne, proto selže i TLS a HTTP. Je to správně a stojí to za zmínku v prezentaci.
4. Spec 20: odškrtnout hotové úkoly.

### Jakub: platforma, web, prezentace

1. Push všeho, co je lokálně (oba repa).
2. Kořenový `README.md` (proposal: zveřejnění jako open-source). Co to je, architektura, jak spustit, odkazy na specy.
3. ~~Web: stránka „Kontrola sběru metrik“~~ hotovo 29. 11. (demo režim), v clusteru čeká na scrape-check.
4. Aktualizovat `docs/handoff.md` (část „Stav“ je k 24. 11.).
5. Prezentace: výsledky měření, demo podle stránky Testovací scénáře, slepá místa (C02, K4).
6. Modul 3 (spec 60): Chaos Mesh v infra repu, `scenarios/K-chaos`, web stránka. Jen pokud je hotové 1–5.

## Zprávy ke zkopírování

**Jana:**
> Ahoj Jano, heads up: web je na https://radar.gphoenix.eu a měření agenta je hotové (12/12, docs/results). Proposal ale
> slibuje kontrolu sběru metrik bez AI a srovnání s agentem, a to stojí na tvém scrape-check (spec 30), který v repu
> ještě není. Přístup do clusteru nepotřebuješ: v scenarios/fixtures/ je snímek dat ze všech scénářů S00–S10
> (Service, EndpointSlice, monitory, Prometheus CR i targety), stačí mockovat API. Pozor, SC8 ze spec 30 vrací
> falešné série (detail v README fixtures). Prosím: 1) apps/scrape-check SC1–SC8 + CLI/MCP, 2) testy na S00–S10,
> 3) baseline „první fail → příčina“ na sadě test do docs/results/baseline.csv. Detail: docs/tym/2026-11-29-stav-a-zadani.md. Commituj jako autorka,
> ostatní jako Co-authored-by.

**Adam:**
> Ahoj Adame, heads up: agent běží v clusteru, Sonnet na sadě test 12/12 (docs/results/measurement.csv), web má stránku
> Diagnostika metrik, která volá tvého agenta přes A2A. Zbývá DoD spec 40: sada dev se Sonnetem (min. 6/7).
> Měříš sám z webu: Testovací scénáře → Měření agenta (tabulka + CSV), přístup do clusteru nepotřebuješ. Model se
> přepíná MR v agent/agent.yaml (já mergnu), po měření zpět na haiku. Až Jana dodá scrape-check, zapojit ho do agenta
> a zopakovat měření. Detail: docs/tym/2026-11-29-stav-a-zadani.md.

**Anna:**
> Ahoj Anno, heads up: přidali jsme cert scénáře C00–C07 (scenarios/C-cert-check, namespace scn-cert) a cert-check
> na nich v clusteru dává správné výsledky, uvidíš je na https://radar.gphoenix.eu → Testovací scénáře. Proposal slibuje
> i „ověří, že existuje alert na vypršení“, to zatím neděláme. Prosím CC6 alert_present (nejdřív do spec 20), pak
> targets[] přímo z cert-check a odškrtnout spec 20. Detail: docs/tym/2026-11-29-stav-a-zadani.md.

## Aktualizace 29. 11. večer: všechno integrované a ověřené v clusteru

Úkoly výše jsou hotové, nic dalšího pro tým nezbývá (kromě prezentace):

| Kdo | Co | Ověření v clusteru |
|---|---|---|
| Jana | scrape-check SC1–SC8, CLI, MCP, `POST /api/v1/check`, baseline 3/4 | Sběr metrik na S00–S10: první fail u každého scénáře odpovídá spec 30 |
| Anna | edge cases, CC6 `alert_present`, `targets[]` | 12 cílů, CC6 pass u hostů s daty, warn u `cc-nosecret` (bez Secretu nejsou data) |
| Adam | scrape_check v agentovi, testy hubble-mcp na Windows, DoD spec 40 | dev 7/7, test 3× 12/12 se scrape-check (15 s, 0,064 USD) |
| Jakub | web (Sběr metrik, Řízená porucha, měření), modul 3 | K1 alert 70 s, K2 alert 80–90 s, K4 slepé místo |

Agent je zpět na Haiku. Kritérium úspěchu z proposalu: agent 12/12 vs. bez agenta 3/4.
