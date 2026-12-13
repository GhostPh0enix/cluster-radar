# Scénář videa (asi 3:00)

Dva hlasy (klony z `nahravka-hlasu.md`), každá replika má číslo:
- **P = PETRA**: správkyně e-shopu Pražírna, uživatelka. Přirozeně, ve stresu, nakonec se jí uleví.
- **G = PRŮVODKYNĚ** (G jako guide): představuje Cluster Radar. Klidně, věcně, sebejistě.

Repliky po postavách k nahrání: `dabing.md`. Každou repliku ulož jako samostatný soubor pojmenovaný číslem
(`P01.mp3`, `G01.mp3`, …) do `video/hlas/`. Podle čísel se zvuk složí s obrazem.

Obraz: karty `karty/*.png` a klipy z `record.mjs` (web na **čistých datech**, vše se přidává až ve videu).
Tučně jsou sekundy v původním klipu (`out/*.webm`, nahráno 13. 12.) a pokyn ke střihu. Čekání na agenta se zrychlí
nebo vystřihne, krátký obraz pod delší replikou se podrží (freeze).

## Úvodní karta (`karty/uvod.png`, asi 0:00–0:05)

| # | Obraz | Text |
|---|---|---|
| G01 | logo, „Cluster Radar – Příčinu problému v Kubernetes najde za vás.“ | „Cluster Radar. Asistent, který v Kubernetes najde příčinu problému za vás.“ |

## Scéna 0: Úvod (klip `uvod`, asi 0:05–0:15)

| # | Obraz | Text |
|---|---|---|
| G02 | Přehled Cluster Radaru, prázdné dlaždice · **0–9 s celé** | „Takhle vypadá hned po instalaci. Žádná data, nic nastaveného. Podívejme se, jak s ním začne úplně běžná správkyně.“ |

## Scéna 1: Metriky (klip `metriky`, asi 0:15–0:50)

| # | Obraz | Text |
|---|---|---|
| P01 | Grafana „Pražírna – služby“, `shop/reviews`, „No data“ · **3–7 s** | „Služba reviews: No data. Proč mi zase nechodí metriky?“ |
| G03 | kurzor přejíždí prázdné panely · **7–12 s** | „Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.“ |
| G04 | Cluster Radar, Metriky: „Zatím nesledujete žádnou službu“ · **12–15 s** | „V Radaru zatím nic nesledujeme. Nevadí, prostě se zeptáme.“ |
| P02 | psaní dotazu · **15–24 s, zrychlit 2×** | „Nefungují mi metriky ze služby reviews. Proč?“ |
| G05 | agent prověřuje · **24–36 s, zrychlit 2,5×** | „Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.“ |
| G06 | odpověď agenta · **36–45 s** | „ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.“ |
| G07 | chat se zavře, v tabulce přibyl řádek `shop/reviews` · **46–49 s, freeze** | „A službu si Radar rovnou přidal mezi sledované. Příště ji zkontroluje sám.“ |
| P03 | (podrž) · **49 s, freeze** | „Aha! Takže stačí opravit jeden řádek.“ |

## Scéna 2: Certifikát (klip `certifikat`, asi 0:50–1:20)

| # | Obraz | Text |
|---|---|---|
| P04 | prohlížeč: chyba certifikátu na pay.gphoenix.eu · **0–5 s** | „A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.“ |
| G08 | Certifikáty: „Zatím nesledujete žádnou doménu“, pod tím domény nalezené v clusteru · **6–9 s, zpomalit nebo freeze** | „Radar sám našel všechny HTTPS domény v clusteru. Ani tady nemusíme nic nastavovat.“ |
| P05 | otevře se chat, psaní dotazu · **9–15 s** | „Proč pay.gphoenix.eu hází SSL chybu?“ |
| G09 | agent prověřuje · **15–59 s, vystřihnout na 4 s** | „Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.“ |
| G10 | odpověď agenta · **60–66 s** | „Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. Víme přesně, co opravit.“ |
| G11 | chat se zavře, pay.gphoenix.eu je v tabulce s chybou · **67–70 s** | „Doména se sama přidala mezi sledované. Až certifikát opravíte, Radar to pozná.“ |
| P06 | (podrž) · **71 s, freeze** | „To by mě nenapadlo ani za hodinu.“ |

## Scéna 3: Řízená porucha (klip `porucha`, asi 1:20–1:55)

| # | Obraz | Text |
|---|---|---|
| P07 | Porucha: „Zatím žádný test“ · **0–4 s, freeze na 6 s** | „Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.“ |
| G12 | klik na „Nový test“ · **4–7 s** | „Výpadek si vyzkoušejte dřív, než přijde doopravdy. Test nemusíte psát, stačí ho popsat.“ |
| P08 | psaní dotazu · **7–12 s** | „Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?“ |
| G13 | agent prověřuje (vystřihnout na pár sekund) · **12–48 s, vystřihnout na 4 s** | „Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.“ |
| G14 | karta návrhu testu · **49–56 s** | „Výpadek obou služeb na dvě minuty. Hlídá je alert PrazirnaServiceDown, takže by měl přijít.“ |
| G15 | klik na „Uložit“, test se objeví v seznamu · **57–61 s** | „Test se uloží a spustíte ho kdykoli znovu, jedním kliknutím.“ |
| P09 | (podrž) · **61–66 s** | „Konečně to budeme vědět dřív než zákazníci.“ |

## Stav projektu (karta `karty/stav.png`, asi 1:55–2:40)

Karta stojí, při střihu jemný zoom nebo zvýraznění sloupce, o kterém se mluví.

| # | Obraz | Text |
|---|---|---|
| G16 | sloupec Hotovo, moduly | „Co jsme stihli: tři moduly. Kontrolu certifikátů, kontrolu sběru metrik a řízenou poruchu, která byla v plánu jen jako volitelná. Nad nimi celou agentní nadstavbu.“ |
| G17 | Hotovo, štítky deterministicky a agent | „Kontroly jsou deterministické a rychlé. Agent hledá příčinu: u metrik automaticky, u certifikátů a poruch na vyžádání v chatu. A navrhuje testy poruch.“ |
| G18 | Hotovo, čísla | „Na testovací sadě našel agent správnou příčinu ve dvanácti z dvanácti případů, bez agenta to bylo tři ze čtyř. Řízená porucha zachytila alert do minuty a odhalila slepé místo na zátěži procesoru.“ |
| G19 | sloupec Z uživatelského testování | „Uživatelské testování nám rozhraní hodně změnilo. Původně v něm bylo moc textu, teď vidíte jen výsledek. A agent byl schovaný na samostatné stránce, u problému se nedalo zeptat. To mátlo, proto je teď tlačítko Zeptat se všude a začít se dá úplně od nuly.“ |
| G20 | sloupec Do budoucna | „Do budoucna chceme agenta pro obecný troubleshooting. Ne jen co spadlo, ale proč spolu dvě služby nekomunikují: projde DNS, síťové politiky, ingress, TLS i aplikaci, z obou směrů toku.“ |
| G21 | Do budoucna, Odloženo | „Odložili jsme živý průběh kroků agenta, instalaci jedním příkazem a síťové poruchy, které na našem clusteru nejdou. Návod na nasazení do jiného clusteru už ale máme.“ |

## Závěrečná karta (`karty/konec.png`, asi 2:40–2:45)

| # | Obraz | Text |
|---|---|---|
| G22 | logo, „Příčinu najde za vás.“, odkaz na repozitář | „Cluster Radar. Příčinu najde za vás.“ |
