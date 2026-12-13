# Scénář videa (asi 2:30, s předmluvou)

Dvě mluvčí, každá replika má číslo:
- **J = JANA** (uživatelka, správkyně e-shopu Pražírna). Přirozeně, ve stresu, pak překvapená a s úlevou.
- **A = ANNA** (průvodkyně). Klidně, věcně, sebejistě.

Texty k vložení do ElevenLabs: `elevenlabs-jana.txt`, `elevenlabs-anna.txt`. Hotové nahrávky:
`Hlas/Jana.mp3` a `Hlas/Anna.mp3` (repliky v pořadí čísel, oddělené pauzou). Jména ve videu nezazní.

Stavba: nejdřív nejzáludnější chyba (wow během prvních 40 s), pak titulní karta, certifikát, řízená porucha
s výsledkem, krátký stav projektu a závěr. Mezi scénami prolínačky, v poruše střih „o pár minut později“.
Klipy: `out/platby.webm`, `out/certifikat.webm`, `out/porucha.webm` (web na čistých datech).

## 0. Předmluva (asi 0:00–0:15, chibi obrázky Jany a Anny)

Anna představí Janu a její situaci. Text k nahrání zvlášť: `elevenlabs-anna-predmluva.txt` → `Hlas/Anna-predmluva.mp3`.
Pod každou replikou jiný obrázek (chibi Jana a Anna podle chvíle).

| # | Obraz | Text |
|---|---|---|
| B01 | chibi Jana u notebooku, logo Pražírny / kávy | „Tohle je Jana. Stará se o Kubernetes e-shopu Pražírna, který prodává kávu po celém Česku.“ |
| B02 | chibi Jana obklopená ikonami (služby, zámek certifikátu, graf, zvonek alertu) | „Desítky služeb, certifikáty, metriky a alerty. A jen jedna Jana.“ |
| B03 | chibi Jana ve stresu, červené varování | „A zrovna dnes ráno se jí zase něco rozbilo.“ |

## 1. Úvod naostro: platby (klip `platby`, asi 0:00–0:40)

Nejzáludnější scénář (S08): Kyverno politika sama vytvoří default-deny NetworkPolicy. V Prometheu to vypadá jako
obyčejný timeout, konfigurace sběru je v pořádku. Bez agenta to pravidla neodhalí (3/4).

| # | Obraz | Text |
|---|---|---|
| J01 | Grafana „Pražírna – služby“, payments, „No data“ | „Zase! Zákazníci nemůžou zaplatit a z plateb nechodí žádná data.“ |
| A01 | kurzor po prázdných panelech | „Konfigurace přitom vypadá v pořádku. Takové chyby se ručně hledají hodiny.“ |
| A02 | Cluster Radar, Metriky: „Zatím nesledujete žádnou službu“ | „Cluster Radar je čerstvě nainstalovaný. Stačí se zeptat.“ |
| J02 | psaní dotazu | „Proč nechodí metriky ze služby payments?“ |
| A03 | agent prověřuje (zrychlit) | „Agent projde konfiguraci, Prometheus i síťové toky. V clusteru nic nemění.“ |
| A04 | odpověď agenta | „Provoz z Promethea zahazuje síťová politika, kterou nikdo ručně nepsal. Vytvořila ji bezpečnostní politika Kyverna pro platební služby.“ |
| J03 | chat se zavře, služba payments přibyla v tabulce | „Cože? Tak to by mě fakt nenapadlo.“ |

## 2. Titulní karta (`karty/uvod.png`, prolínačka)

| # | Obraz | Text |
|---|---|---|
| A05 | logo, „Slepé místo v Kubernetes najde za vás.“ | „Cluster Radar. Slepé místo najde za vás.“ |

## 3. Certifikát (klip `certifikat`, prolínačka)

| # | Obraz | Text |
|---|---|---|
| J04 | prohlížeč: chyba certifikátu na pay.gphoenix.eu | „A teď web plateb hlásí chybu certifikátu!“ |
| A06 | Certifikáty: nic nesledované, pod tím domény nalezené v clusteru | „Radar sám našel všechny domény v clusteru.“ |
| J05 | chat, psaní dotazu | „Proč pay.gphoenix.eu hází SSL chybu?“ |
| A07 | odpověď (čekání vystřihnout), doména přibyla v tabulce | „Certifikát je vystavený jen na payments.gphoenix.eu. A doména se sama přidala mezi sledované.“ |

## 4. Řízená porucha (klip `porucha`, prolínačka)

| # | Obraz | Text |
|---|---|---|
| J06 | Porucha: „Zatím žádný test“ | „Minulý měsíc spadly objednávky a nikdo si toho nevšiml. Volali až zákazníci.“ |
| A08 | klik na „Nový test“ | „Výpadek si vyzkoušejte dřív. Test stačí popsat.“ |
| J07 | psaní dotazu | „Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?“ |
| A09 | návrh testu, Uložit, Spustit (čekání na agenta vystřihnout) | „Agent navrhne test na míru a jedním kliknutím ho spustíme.“ |
| – | karta „O pár minut později“ (bez hlasu, 1,5 s) | – |
| A10 | výsledek: „Alert přišel za 61 s“ (klip 274–280 s) | „Alert přišel a služby se samy obnovily. Výpadku by si někdo všiml.“ |
| J08 | (podrž výsledek) | „Konečně to víme dřív než zákazníci.“ |

## 5. Stav projektu (`karty/stav.png`, zvýrazňuje se část, o které je řeč)

| # | Obraz | Text |
|---|---|---|
| A11 | Hotovo + „3 + agent“ | „Stihli jsme všechny tři moduly, i volitelnou řízenou poruchu, a nad nimi agenta na každé stránce.“ |
| A12 | graf S agentem / Bez agenta | „Agent našel správnou příčinu ve dvanácti z dvanácti případů. Bez něj ve třech ze čtyř.“ |
| A13 | Z testování s uživateli | „Testování s uživateli rozhraní zjednodušilo: méně textu a tlačítko Zeptat se všude.“ |
| A14 | Příště | „Příště: agent, který projde všechny vrstvy a zjistí, proč spolu dvě služby nekomunikují.“ |

## 6. Závěr (`karty/konec.png`, pomalé ztmavení)

| # | Obraz | Text |
|---|---|---|
| A15 | logo, „Slepé místo najde za vás.“, odkaz na repozitář | „Cluster Radar. Slepé místo najde za vás.“ |
