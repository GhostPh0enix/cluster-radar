# Chibi Anna: 4 obrázky k dialogu

Styl stejný jako Jana (`chibi/IANA/`): anime chibi, výrazné obrysy, polopostava, průhledné pozadí, PNG.
Anna je průvodkyně: klidná, sebejistá, nikdy ve stresu. Návrh vzhledu: tmavá mikina nebo sako s fialovým akcentem a
logem Cluster Radar (půlka kormidla, půlka radaru), aby se na první pohled lišila od Jany.

Obrázky ulož do `video/chibi/ANNA/` s číslem na konci jako u Jany (`…-1.png` až `…-4.png`).

| Č. | Výraz a póza | Kdy ho použije |
|---|---|---|
| **1** | **Vřelá průvodkyně:** přátelský úsměv, otevřená dlaň ukazuje stranou (na Janu nebo do obrazovky) | představuje Janu a provádí, co se na obrazovce děje |
| **2** | **Sebevědomá vysvětlovačka:** jistý pohled, mírný úsměv, zdvižený ukazováček („tady je to“) | vysvětluje, jak agent pracuje a proč se chyba děje |
| **3** | **Radost spolu s Janou:** široký vřelý úsměv, palec nahoru nebo tleskání | když se problém vyřeší a všechno funguje |
| **4** | **Hrdá prezentace:** ruka v bok nebo ukazuje na logo či graf, hrdý úsměv | slogan, výsledky projektu, závěr |

## Celý dialog (Jana jen pro kontext, ta už obrázky má)

Jana: 1 = stres, 2 = přemýšlí a píše dotaz, 3 = vítězná radost, 4 = spokojená.

### Předmluva

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| B01 | Anna | **1** vřelá | „Tohle je Jana. Stará se o Kubernetes e-shopu Pražírna, který prodává kávu po celém Česku.“ | představení Jany |
| B02 | Anna | **1** vřelá | „Desítky služeb, certifikáty, metriky a alerty. A jen jedna Jana.“ | Jana a její starosti |
| B03 | Anna | **1** vřelá (s šibalským podtónem) | „A zrovna dnes ráno se jí zase něco rozbilo.“ | přechod do problému |

### Platby: nejzáludnější chyba

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| J01 | Jana | 1 stres | „Zase! Zákazníci nemůžou zaplatit a z plateb nechodí žádná data.“ | Grafana: payments DOWN |
| A01 | Anna | **2** sebevědomá | „Konfigurace přitom vypadá v pořádku. Takové chyby se ručně hledají hodiny.“ | prázdné grafy |
| A02 | Anna | **1** vřelá | „Cluster Radar je čerstvě nainstalovaný. Stačí se zeptat.“ | prázdný Radar, otevírá se chat |
| J02 | Jana | 2 píše | „Proč nechodí metriky ze služby payments?“ | píše dotaz |
| A03 | Anna | **2** sebevědomá | „Agent projde konfiguraci, Prometheus i síťové toky. V clusteru nic nemění.“ | agent prověřuje |
| A04 | Anna | **2** sebevědomá | „Provoz z Promethea zahazuje síťová politika, kterou nikdo ručně nepsal. Vytvořila ji bezpečnostní politika Kyverna pro platební služby.“ | odpověď agenta: Kyverno |
| J03 | Jana | 3 vítězná radost | „Cože? Tak to by mě fakt nenapadlo.“ | služba přibyla v tabulce |

### Titulní karta

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| A05 | Anna | **4** hrdá | „Cluster Radar. Slepé místo najde za vás.“ | logo |

### Certifikát

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| J04 | Jana | 1 stres | „A teď web plateb hlásí chybu certifikátu!“ | chyba v prohlížeči |
| A06 | Anna | **1** vřelá | „Radar sám našel všechny domény v clusteru.“ | seznam nalezených domén |
| J05 | Jana | 2 píše | „Proč pay.gphoenix.eu hází SSL chybu?“ | píše dotaz |
| A07 | Anna | **2** sebevědomá | „Certifikát je vystavený jen na payments.gphoenix.eu. A doména se sama přidala mezi sledované.“ | odpověď, doména v tabulce |

### Řízená porucha

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| J06 | Jana | 1 stres | „Minulý měsíc spadly objednávky a nikdo si toho nevšiml. Volali až zákazníci.“ | prázdná stránka Porucha |
| A08 | Anna | **1** vřelá | „Výpadek si vyzkoušejte dřív. Test stačí popsat.“ | klik na Nový test |
| J07 | Jana | 2 píše | „Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?“ | píše zadání |
| A09 | Anna | **2** sebevědomá | „Agent navrhne test na míru a jedním kliknutím ho spustíme.“ | návrh testu, Spustit |
| A10 | Anna | **3** radost | „Alert přišel a služby se samy obnovily. Výpadku by si někdo všiml.“ | Alert přišel za 61 s |
| J08 | Jana | 4 spokojená | „Konečně to víme dřív než zákazníci.“ | výsledek |

### Stav projektu a závěr

| # | Kdo | Obrázek | Co říká | Co je vidět |
|---|---|---|---|---|
| A11 | Anna | **4** hrdá | „Stihli jsme všechny tři moduly, i volitelnou řízenou poruchu, a nad nimi agenta na každé stránce.“ | Hotovo |
| A12 | Anna | **4** hrdá | „Agent našel správnou příčinu ve dvanácti z dvanácti případů. Bez něj ve třech ze čtyř.“ | graf 12/12 a 3/4 |
| A13 | Anna | **2** sebevědomá | „Testování s uživateli rozhraní zjednodušilo: méně textu a tlačítko Zeptat se všude.“ | Z testování s uživateli |
| A14 | Anna | **1** vřelá | „Příště: agent, který projde všechny vrstvy a zjistí, proč spolu dvě služby nekomunikují.“ | Příště |
| A15 | Anna | **4** hrdá | „Cluster Radar. Slepé místo najde za vás.“ | závěrečná karta |

Kolikrát se který obrázek Anny objeví: 1 vřelá 7×, 2 sebevědomá 6×, 3 radost 1×, 4 hrdá 4×.
