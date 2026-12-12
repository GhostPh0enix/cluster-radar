# Plán do odevzdání (12. 12. 2026)

Co se odevzdává: soubor `ODEVZDANI.md` (tým, odkaz na video, odkaz na repo). Odevzdává jeden člověk.
Hodnotí se hlavně video: ne co jsme naprogramovali, ale jak se změní život uživatele. Scénář videa: `docs/video-scenar.md`.

Cíl posledních změn: z „tří modulů a agenta na metriky“ udělat **jednoho asistenta pro Kubernetes**, kterého se na
každé stránce zeptám přirozeně („proč grafana.x hází SSL chybu?“, „otestuj, jestli si všimneme pádu aplikace“) a který
k odpovědi použije naše deterministické nástroje.

## Rozhodnutí (potvrzeno 12. 12.)

Termín není omezující, počítáme se všemi fázemi včetně F3.

| # | Otázka | Návrh | Proč |
|---|---|---|---|
| R1 | Jeden agent, nebo agent pro každou stránku? | **Jeden obecný agent `radar`** se všemi nástroji. Každá stránka mu k dotazu přidá kontext („stránka Certifikáty, poslední výsledek …“). | Jeden prompt a jedna sada nástrojů, kterou udržujeme. Kontext stránky dá zaměření bez tří kopií. |
| R2 | Co se stávajícím `scrape-investigator`? | **Nechat beze změny** a měřit dál na něm. | Výsledky 12/12 a srovnání bez agenta se nesmí rozbít těsně před odevzdáním. |
| R3 | Certifikáty: začít s nulou a domény přidávat? | **Sledované domény začínají prázdné.** Dva seznamy: *Sledované* (přidané ručně nebo vybrané) a *Nalezené v clusteru* z Ingress a Gateway, kde jde zaškrtnout, které přidat (nebo všechny). Pole pro vlastní doménu i mimo cluster, např. `www.example.cz`. Doménu jde odebrat. | Uživatel rozhoduje, co sleduje, a zároveň vidí automatické zjištění, které je hlavní výhoda proti ručním nástrojům. |
| R4 | Smí agent vidět Secrety? | **Ne.** Nástroje vrací jen veřejná metadata certifikátu (subjekt, SAN, vydavatel, platnost, otisk). Privátní klíč a obsah Secretu nikdy. | Bezpečnost: agent má jen čtecí RBAC bez `get secrets`, Secret čte cert-check. |
| R5 | Poruchy navržené agentem | Agent z věty vytvoří **návrh** scénáře (JSON), web ho ověří proti povolenému seznamu, člověk potvrdí, uloží se a jde opakovat. Povolené: PodChaos, StressChaos, NetworkPolicy v označených namespace a **simulovaný výpadek nodu**: `cordon` vybraného workeru + PodChaos na všechny pody povolených namespace na tom nodu; po `duration` chaos-check pody pustí a node `uncordon`. Skutečné vypnutí VM (OpenStack API) ne. | Chaos Mesh sám node vypnout neumí (PhysicalMachineChaos potřebuje chaosd na hostu, Talos ho nemá; AWS/GCP/AzureChaos na OpenStacku nejsou). Simulace ukáže totéž z pohledu aplikace a alertů a vrátí se sama. Agent zůstává jen pro čtení, zapisuje chaos-check po potvrzení člověkem. |
| R6 | Balení pro cizí cluster | Bonus až po F1–F2. Helm chart s autodetekcí a volitelnými moduly. | Do videa stačí jedna věta a schéma, implementace není nutná. |

## Fáze

### F0: hned, malé (Jakub + Claude)
- `ODEVZDANI.md`: kostra (tým, odkazy).
- `docs/video-scenar.md`: scénář videa, doladit s týmem.
- Grafana dashboard pro úvod videa: proměnná `service`, grafy z podinfo. Pro scn-07 ukáže „No data“. ConfigMap
  s labelem `grafana_dashboard` v Gitu (kps sidecar). **Jana + Jakub.**

### F1: jádro pro video (paralelně, kontrakty se domluví první den)
| Část | Vlastník | Co | Hotovo, když |
|---|---|---|---|
| F1a nástroje certifikátů | **Anna** | cert-check dostane MCP server (stejně jako scrape-check): `cert_check_host(host, port=443)` (DNS, TLS handshake, řetěz, SAN, platnost, HTTP; jen veřejná data), `cert_check_cluster(namespace?)` (běh jako dnes, výsledek bez Secretů), `cert_targets()` (co je v clusteru k nalezení). Plus HTTP `POST /api/v1/check-host` pro web. | Testy, MCP volatelné z Kagentu, žádné pole s obsahem Secretu. |
| F1b agent `radar` | **Adam** | `agent/radar.yaml`: obecný prompt s rozcestníkem podle tématu (metriky / certifikáty / porucha / obecný dotaz). Nástroje: kagent-tools-ro, scrape_check, hubble, cert_* (F1a), čtení scénářů a běhů chaos-check. Výstup: text + JSON s `topic`, `root_cause`/`finding`, `confidence`, `steps`, `evidence`, `recommendation`. Pro poruchy navíc `chaos_proposal`. | 5 ukázkových dotazů (scn-07, cc-wrongsan, cc-expired, „za jak dlouho vyprší grafana“, „co znamená ResolvedRefs=False“) dává správnou odpověď. |
| F1c chat na stránkách | **Jakub** | Komponenta `AgentChat` (boční panel), na Certifikátech, Metrikách, Poruše i na stránce Agent. Posílá dotaz + kontext stránky na backend → A2A agent `radar`. Certifikáty: sledované domény (přidat/odebrat, nalezené v clusteru, R3), výsledek po doméně. | V demo režimu i v clusteru projde celý tok „dotaz → kroky → odpověď“. |
| F1d scénáře s reálnými doménami | **Anna + Jana** | Do Scénářů doplnit, na co se ptát (naše `cc-*`, `radar/argo/grafana.gphoenix.eu`), a očekávané odpovědi pro nové dotazy agenta. | Každý dotaz z videa má scénář se známou odpovědí. |

### F2: poruchy od agenta (Jakub + Adam)
- chaos-check přijme ad-hoc scénář (stejné schéma jako `scenarios.yaml`, validace: kind ∈ {PodChaos, StressChaos,
  NetworkPolicy, NodeDrain}, namespace s labelem `cluster-radar/chaos=allowed`, max 5 min). `NodeDrain` = cordon
  workeru + PodChaos na pody povolených namespace na něm, na konci uncordon (i při chybě, finalizer). Jen workery,
  nikdy control plane, nejvýš jeden node naráz. RBAC chaos-check rozšířit o `patch nodes` (jen pole unschedulable).
- Web: „Popiš test“ → agent vrátí `chaos_proposal` → náhled (co, kde, jak dlouho, jaký alert čekáme) → Uložit / Spustit.
  Uložené scénáře v DB webu, jdou opakovat.
- Ověřit v clusteru K1, K2, K4 a jeden scénář vytvořený agentem.

### F3: balení (Jakub)
- Helm chart „nainstaluj do svého clusteru“: autodetekce Prometheu (Service s labelem operátoru), Hubble Relay,
  Kagent; moduly bez závislosti se vypnou samy. Certifikáty se naplní z Ingress/Gateway, metriky z ServiceMonitorů.
- README „Instalace za 5 minut“. Ověřit instalací do čistého clusteru (kind lokálně), ve videu krátký záběr.

### F4: video a odevzdání (všichni)
- **Validace s 2–5 lidmi** (zadání to chce): spolužáci/kolegové, kteří znají Kubernetes. Úloha: „ze služby scn-08
  nechodí metriky, zjisti proč“ nejdřív bez Radaru (kubectl, Grafana), pak s ním. Měřit čas, zapsat jednu citaci.
  Výsledky do `docs/results/validace.md`. **Jana** (navazuje na měření).
- Natočit podle `docs/video-scenar.md` (3–4 min), čistý střih, dobrý mikrofon. Hlas: jeden člověk.
- `ODEVZDANI.md` doplnit odkaz na video, odevzdá Jakub.

## Pořadí a závislosti

```
F0 ─┬─ F1a (Anna) ──┐
    ├─ F1b (Adam) ──┼─ F1c (Jakub) ── F2 ── natočení
    └─ F1d (Anna+Jana)          F4 validace (Jana) běží souběžně s F2
F3 (Jakub) paralelně s F2, po F1
```

Kontrakty (první den, Claude navrhne do spec): **spec 21** nástroje cert-check pro agenta, **spec 42** agent `radar`
(vstup s kontextem stránky, výstupní JSON), **spec 51** chat ve webu, **spec 61** ad-hoc scénáře poruch.

## Rizika

- Nový agent zhorší přesnost → R2 (měříme dál na `scrape-investigator`).
- Nedostupný MCP server shodí celý běh agenta (Kagent 0.10) → cert-check MCP nasadit a ověřit dřív, než ho agent dostane.
- Poruchy na sdíleném clusteru → R5 (jen označené namespace, žádné nody).
- Čas: pokud se nestihne F2, video ukáže poruchy z hotových K1/K4 a agent jen vysvětluje výsledek.
