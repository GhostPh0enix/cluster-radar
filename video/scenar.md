# Scénář a dabing videa (asi 2:30)

Dva hlasy (klony z `nahravka-hlasu.md`):
- **PETRA**: správkyně e-shopu Pražírna, uživatelka. Přirozeně, ve stresu, nakonec se jí uleví.
- **PRŮVODKYNĚ**: představuje Cluster Radar. Klidně, věcně, sebejistě.

Obraz = klipy z `record.mjs` (`uvod`, `metriky`, `certifikat`, `porucha`, `stav`). Web je při nahrávání přepnutý na
**čistá data** (skript to udělá sám): žádná historie, nic sledovaného, Radar se používá od nuly a služby a domény se
přidávají až během videa. Časy jsou odhad, přesné sekundy doplníme po nahrání (čekání na agenta se zrychlí nebo
vystřihne). V ElevenLabs generuj každou repliku zvlášť; PETRA vyšší Style, PRŮVODKYNĚ vyšší Stability.

## Scéna 0: Úvod (klip `uvod`, asi 0:00–0:10)

| Obraz | Kdo | Text |
|---|---|---|
| Přehled Cluster Radaru, prázdné dlaždice | PRŮVODKYNĚ | „Tohle je Cluster Radar hned po instalaci. Žádná data, nic nastaveného. Podívejme se, jak s ním začne úplně běžná správkyně.“ |

## Scéna 1: Metriky (klip `metriky`, asi 0:10–0:45)

| Obraz | Kdo | Text |
|---|---|---|
| Grafana „Pražírna – služby“, `shop/reviews`, „No data“ | PETRA | „Služba reviews: No data. Proč mi zase nechodí metriky?“ |
| kurzor přejíždí prázdné panely | PRŮVODKYNĚ | „Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.“ |
| Cluster Radar, Metriky: „Zatím nesledujete žádnou službu“ | PRŮVODKYNĚ | „V Radaru zatím nic nesledujeme. Nevadí, prostě se zeptáme.“ |
| psaní dotazu (zrychlit) | PETRA | „Nefungují mi metriky ze služby reviews. Proč?“ |
| agent prověřuje (zrychlit) | PRŮVODKYNĚ | „Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.“ |
| odpověď agenta | PRŮVODKYNĚ | „ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.“ |
| chat se zavře, v tabulce přibyl řádek `shop/reviews` | PRŮVODKYNĚ | „A službu si Radar rovnou přidal mezi sledované. Příště ji zkontroluje sám.“ |
| (podrž) | PETRA | „Aha! Takže stačí opravit jeden řádek.“ |

## Scéna 2: Certifikát (klip `certifikat`, asi 0:45–1:15)

| Obraz | Kdo | Text |
|---|---|---|
| prohlížeč: chyba certifikátu na pay.gphoenix.eu | PETRA | „A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.“ |
| Certifikáty: „Zatím nesledujete žádnou doménu“, pod tím domény nalezené v clusteru | PRŮVODKYNĚ | „Radar sám našel všechny HTTPS domény v clusteru. Ani tady ale nemusíme nic nastavovat.“ |
| otevře se chat, psaní dotazu | PETRA | „Proč pay.gphoenix.eu hází SSL chybu?“ |
| agent prověřuje (zrychlit) | PRŮVODKYNĚ | „Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.“ |
| odpověď agenta | PRŮVODKYNĚ | „Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. Víme přesně, co opravit.“ |
| chat se zavře, doména pay.gphoenix.eu je v tabulce s červenou chybou | PRŮVODKYNĚ | „Doména se sama přidala mezi sledované. Až certifikát opravíte, Radar to pozná.“ |
| (podrž) | PETRA | „To by mě nenapadlo ani za hodinu.“ |

## Scéna 3: Řízená porucha (klip `porucha`, asi 1:15–1:45)

| Obraz | Kdo | Text |
|---|---|---|
| Porucha: „Zatím žádný test“ | PETRA | „Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.“ |
| klik na „Nový test“ | PRŮVODKYNĚ | „Výpadek si vyzkoušejte dřív, než přijde doopravdy. Test nemusíte psát, stačí ho popsat.“ |
| psaní dotazu | PETRA | „Otestuj výpadek storefrontu a orders-api najednou. Zjistíme to?“ |
| agent prověřuje (vystřihnout na pár sekund) | PRŮVODKYNĚ | „Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.“ |
| karta návrhu testu | PRŮVODKYNĚ | „Výpadek storefrontu na dvě minuty, čekáme alert PrazirnaServiceDown. Pro orders-api doporučí druhý test zvlášť.“ |
| klik na „Uložit“, test se objeví v seznamu | PRŮVODKYNĚ | „Test se uloží a spustíte ho kdykoli znovu, jedním kliknutím.“ |
| (podrž) | PETRA | „Konečně to budeme vědět dřív než zákazníci.“ |

## Scéna 4: Stav projektu (klip `stav`, asi 1:45–2:30)

Celé PRŮVODKYNĚ, kurzor postupně přejíždí sloupce Hotovo → Z uživatelského testování → Do budoucna.

| Obraz | Text |
|---|---|
| sloupec **Hotovo**, moduly | „Co jsme stihli: tři moduly. Kontrolu certifikátů, kontrolu sběru metrik a řízenou poruchu, která byla v plánu jen jako volitelná. Nad nimi celou agentní nadstavbu.“ |
| Hotovo, štítky deterministicky / agent | „Kontroly jsou deterministické a rychlé. Agent hledá příčinu: u metrik automaticky, u certifikátů a poruch na vyžádání v chatu. A navrhuje testy poruch.“ |
| Hotovo, čísla 12/12, 9/9, 40 s, 50 s, CPU | „Na testovací sadě našel agent správnou příčinu ve dvanácti z dvanácti případů, bez agenta to bylo tři ze čtyř. Řízená porucha zachytila alert do minuty a odhalila slepé místo na zátěži procesoru.“ |
| sloupec **Z uživatelského testování** | „Uživatelské testování nám rozhraní hodně změnilo. Původně v něm bylo moc textu, teď vidíte jen výsledek a vysvětlení až na kliknutí. A agent byl schovaný na samostatné stránce, u problému se nedalo zeptat. To mátlo, proto je teď tlačítko Zeptat se všude.“ |
| sloupec **Do budoucna** | „Do budoucna chceme agenta pro obecný troubleshooting. Ne jen co spadlo, ale proč spolu dvě služby nekomunikují: projde DNS, síťové politiky, ingress, TLS i aplikaci, z obou směrů toku.“ |
| Do budoucna, Odloženo | „Odložili jsme živý průběh kroků agenta, instalaci jedním příkazem a síťové poruchy, které na našem clusteru nejdou. Návod na nasazení do jiného clusteru už ale máme.“ |

## Konec (asi 2:30–2:35)

| Obraz | Kdo | Text |
|---|---|---|
| logo Cluster Radar | PRŮVODKYNĚ | „Cluster Radar. Příčinu najde za vás.“ |
