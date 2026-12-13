# Scénář videa (asi 3:00)

Dva hlasy (klony z `nahravka-hlasu.md`), každá replika má číslo:
- **J = JANA** (uživatelka): správkyně e-shopu Pražírna. Přirozeně, ve stresu, nakonec se jí uleví.
- **A = ANNA** (průvodkyně): představuje Cluster Radar. Klidně, věcně, sebejistě.

Texty k vložení do ElevenLabs: `elevenlabs-jana.txt` a `elevenlabs-anna.txt` (jedna nahrávka na mluvčí, repliky v
pořadí J01…, A01… oddělené dlouhou pauzou). Hotové nahrávky ulož jako `video/hlas/jana.mp3` a `video/hlas/anna.mp3`.
Jména ve videu nezazní.

Obraz: karty `karty/*.png` a klipy z `record.mjs` (web na **čistých datech**, vše se přidává až ve videu).
Tučně jsou sekundy v původním klipu (`out/*.webm`, nahráno 13. 12.) a pokyn ke střihu. Čekání na agenta se zrychlí
nebo vystřihne, krátký obraz pod delší replikou se podrží (freeze).

## Úvodní karta (`karty/uvod.png`, asi 0:00–0:05)

| # | Obraz | Text |
|---|---|---|
| A01 | logo, „Cluster Radar – Příčinu problému v Kubernetes najde za vás.“ | „Cluster Radar. Asistent, který v Kubernetes najde příčinu problému za vás.“ |

## Scéna 0: Úvod (klip `uvod`, asi 0:05–0:15)

| # | Obraz | Text |
|---|---|---|
| A02 | Přehled Cluster Radaru, prázdné dlaždice · **0–9 s celé** | „Takhle vypadá hned po instalaci. Žádná data, nic nastaveného. Podívejme se, jak s ním začne úplně běžná správkyně.“ |

## Scéna 1: Metriky (klip `metriky`, asi 0:15–0:50)

| # | Obraz | Text |
|---|---|---|
| J01 | Grafana „Pražírna – služby“, `shop/reviews`, „No data“ · **3–7 s** | „Služba reviews: No data. Proč mi zase nechodí metriky?“ |
| A03 | kurzor přejíždí prázdné panely · **7–12 s** | „Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.“ |
| A04 | Cluster Radar, Metriky: „Zatím nesledujete žádnou službu“ · **12–15 s** | „V Radaru zatím nic nesledujeme. Nevadí, prostě se zeptáme.“ |
| J02 | psaní dotazu · **15–24 s, zrychlit 2×** | „Nefungují mi metriky ze služby reviews. Proč?“ |
| A05 | agent prověřuje · **24–36 s, zrychlit 2,5×** | „Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.“ |
| A06 | odpověď agenta · **36–45 s** | „ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.“ |
| A07 | chat se zavře, v tabulce přibyl řádek `shop/reviews` · **46–49 s, freeze** | „A službu si Radar rovnou přidal mezi sledované. Příště ji zkontroluje sám.“ |
| J03 | (podrž) · **49 s, freeze** | „Aha! Takže stačí opravit jeden řádek.“ |

## Scéna 2: Certifikát (klip `certifikat`, asi 0:50–1:20)

| # | Obraz | Text |
|---|---|---|
| J04 | prohlížeč: chyba certifikátu na pay.gphoenix.eu · **0–5 s** | „A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.“ |
| A08 | Certifikáty: „Zatím nesledujete žádnou doménu“, pod tím domény nalezené v clusteru · **6–9 s, zpomalit nebo freeze** | „Radar sám našel všechny HTTPS domény v clusteru. Ani tady nemusíme nic nastavovat.“ |
| J05 | otevře se chat, psaní dotazu · **9–15 s** | „Proč pay.gphoenix.eu hází SSL chybu?“ |
| A09 | agent prověřuje · **15–59 s, vystřihnout na 4 s** | „Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.“ |
| A10 | odpověď agenta · **60–66 s** | „Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. Víme přesně, co opravit.“ |
| A11 | chat se zavře, pay.gphoenix.eu je v tabulce s chybou · **67–70 s** | „Doména se sama přidala mezi sledované. Až certifikát opravíte, Radar to pozná.“ |
| J06 | (podrž) · **71 s, freeze** | „To by mě nenapadlo ani za hodinu.“ |

## Scéna 3: Řízená porucha (klip `porucha`, asi 1:20–1:55)

| # | Obraz | Text |
|---|---|---|
| J07 | Porucha: „Zatím žádný test“ · **0–4 s, freeze na 6 s** | „Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.“ |
| A12 | klik na „Nový test“ · **4–7 s** | „Výpadek si vyzkoušejte dřív, než přijde doopravdy. Test nemusíte psát, stačí ho popsat.“ |
| J08 | psaní dotazu · **7–12 s** | „Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?“ |
| A13 | agent prověřuje (vystřihnout na pár sekund) · **12–48 s, vystřihnout na 4 s** | „Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.“ |
| A14 | karta návrhu testu · **49–56 s** | „Výpadek obou služeb na dvě minuty. Hlídá je alert PrazirnaServiceDown, takže by měl přijít.“ |
| A15 | klik na „Uložit“, test se objeví v seznamu · **57–61 s** | „Test se uloží a spustíte ho kdykoli znovu, jedním kliknutím.“ |
| J09 | (podrž) · **61–66 s** | „Konečně to budeme vědět dřív než zákazníci.“ |

## Stav projektu (karta `karty/stav.png`, asi 1:55–2:40)

Karta stojí, při střihu jemný zoom nebo zvýraznění sloupce, o kterém se mluví.

| # | Obraz | Text |
|---|---|---|
| A16 | sloupec Hotovo, moduly | „Co jsme stihli: tři moduly. Kontrolu certifikátů, kontrolu sběru metrik a řízenou poruchu, která byla v plánu jen jako volitelná. Nad nimi celou agentní nadstavbu.“ |
| A17 | Hotovo, štítky deterministicky a agent | „Kontroly jsou deterministické a rychlé. Agent hledá příčinu: u metrik automaticky, u certifikátů a poruch na vyžádání v chatu. A navrhuje testy poruch.“ |
| A18 | Hotovo, čísla | „Na testovací sadě našel agent správnou příčinu ve dvanácti z dvanácti případů, bez agenta to bylo tři ze čtyř. Řízená porucha zachytila alert do minuty a odhalila slepé místo na zátěži procesoru.“ |
| A19 | sloupec Z uživatelského testování | „Uživatelské testování nám rozhraní hodně změnilo. Původně v něm bylo moc textu, teď vidíte jen výsledek. A agent byl schovaný na samostatné stránce, u problému se nedalo zeptat. To mátlo, proto je teď tlačítko Zeptat se všude a začít se dá úplně od nuly.“ |
| A20 | sloupec Do budoucna | „Do budoucna chceme agenta pro obecný troubleshooting. Ne jen co spadlo, ale proč spolu dvě služby nekomunikují: projde DNS, síťové politiky, ingress, TLS i aplikaci, z obou směrů toku.“ |
| A21 | Do budoucna, Odloženo | „Odložili jsme živý průběh kroků agenta, instalaci jedním příkazem a síťové poruchy, které na našem clusteru nejdou. Návod na nasazení do jiného clusteru už ale máme.“ |

## Závěrečná karta (`karty/konec.png`, asi 2:40–2:45)

| # | Obraz | Text |
|---|---|---|
| A22 | logo, „Příčinu najde za vás.“, odkaz na repozitář | „Cluster Radar. Příčinu najde za vás.“ |
