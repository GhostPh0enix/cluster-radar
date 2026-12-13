# Scénář krátkého videa (1:30 až 2:00)

Dva hlasy: **Petr** (správce, uživatel) a **Průvodce** (představuje produkt). Obraz = klipy z `record.mjs`.
Časy jsou orientační, čekání na agenta se při střihu zrychlí.

## Scéna 1: Metriky (asi 0:00–0:40), klip `metriky`

| Obraz | Kdo | Text |
|---|---|---|
| Grafana, dashboard Pražírna – služby, služba `reviews`, všude „No data“ | Petr | „Služba reviews: No data. Jak to, že mi nechodí metriky?“ |
| Kurzor přejíždí prázdné panely | Průvodce | „Někde je chyba v konfiguraci sběru.“ |
| Kurzor na „Latence p95“ | Petr | „Pane bože, já se v tom nevyznám. Kdo tu službu nastavoval? Jak to zjistím?“ |
| Přepnutí do Cluster Radaru, stránka Agent | Průvodce | „Žádný strach. Cluster Radar to najde za vás.“ |
| Psaní dotazu, agent prověřuje (zrychlit) | Průvodce | „Agent sám projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.“ |
| Odpověď: věta, problémy, údaje o službě, doporučení | Petr | „Aha. Takže stačí opravit tohle.“ |

## Scéna 2: Certifikát (asi 0:40–1:15), klip `certifikat`

| Obraz | Kdo | Text |
|---|---|---|
| Prohlížeč, `pay.gphoenix.eu`, chyba certifikátu | Petr | „Platby nefungují, certifikát je špatně. Ajajaj, výpadek!“ |
| | Průvodce | „Žádný strach, Cluster Radar to zkontroluje.“ |
| Cluster Radar, Certifikáty, řádek `pay.gphoenix.eu` | Petr | „Já nevím, co se děje. Proč tam ten certifikát není?“ |
| Zeptat se, psaní dotazu | Průvodce | „To není problém. Zeptáme se tady.“ |
| Odpověď agenta | Průvodce | „Certifikát je vystavený na jiné jméno. Víme, který Secret opravit.“ |

## Scéna 3: Řízená porucha (asi 1:15–1:55), klip `porucha`

| Obraz | Kdo | Text |
|---|---|---|
| Cluster Radar, stránka Porucha | Petr | „Minulý týden nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.“ |
| | Průvodce | „Tady Cluster Radar pomůže. Výpadek si vyzkoušíte dřív, než přijde doopravdy.“ |
| Nový test, psaní: „Otestuj náhodný výpadek některých částí služeb storefront a orders-api zároveň…“ | Petr | „Otestuj výpadek těchhle dvou služeb najednou. Zjistíme to?“ |
| Návrh testu od agenta | Průvodce | „Agent navrhne test přesně na míru a řekne, jestli by alert přišel. Spustit ho můžete jedním klikem.“ |

## Konec (asi 1:55–2:00)

| Obraz | Kdo | Text |
|---|---|---|
| Logo nebo úvodní stránka Cluster Radaru | Průvodce | „Cluster Radar. Příčinu najde za vás.“ |
