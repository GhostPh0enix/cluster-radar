# Chibi postavičky: kdy a s jakým výrazem

Anna má 18 replik a stačí na ně **9 obrázků**, protože se výrazy opakují. Jana má 8 replik a **6 obrázků**.
Obrázky ulož do `video/chibi/` jako PNG s průhledným pozadím a pojmenuj je podle sloupce **Soubor**.

Postavička bude v pravém dolním rohu záběru, přes celou obrazovku jen v předmluvě. Když mluví Jana, je v rohu
Jana, když Anna, tak Anna.

## Anna (průvodkyně)

Anna je klidná průvodkyně, která ví, jak to funguje. Nikdy není ve stresu. Mění se jen to, jestli představuje,
vysvětluje, nebo má radost spolu s Janou.

### 1. `anna-predstavuje.png`: vřelý úsměv, otevřená dlaň ukazuje stranou (na Janu)

Představuje Janu divákům, jako by ji uváděla na pódiu.

| # | Co říká | Co je vidět |
|---|---|---|
| B01 | „Tohle je Jana. Stará se o Kubernetes e-shopu Pražírna, který prodává kávu po celém Česku.“ | Jana u notebooku |
| B02 | „Desítky služeb, certifikáty, metriky a alerty. A jen jedna Jana.“ | Jana obklopená ikonami |

### 2. `anna-sibalska.png`: šibalský úsměv, mrknutí, prst u úst nebo pokrčená ramena

Ví, že teď přijde problém, a lehce to napíná.

| # | Co říká | Co je vidět |
|---|---|---|
| B03 | „A zrovna dnes ráno se jí zase něco rozbilo.“ | Jana ve stresu, červené varování |

### 3. `anna-vazna.png`: soustředěná, vážný výraz, ruce zkřížené nebo ruka na bradě

Uznává, že problém je zákeřný. Nepanikaří, ale bere ho vážně.

| # | Co říká | Co je vidět |
|---|---|---|
| A01 | „Konfigurace přitom vypadá v pořádku. Takové chyby se ručně hledají hodiny.“ | Grafana: payments DOWN, prázdné grafy |

### 4. `anna-ukazuje.png`: příjemný úsměv, ukazuje prstem do obrazovky

Klidně provádí, co se na obrazovce děje a co má divák sledovat.

| # | Co říká | Co je vidět |
|---|---|---|
| A02 | „Cluster Radar je čerstvě nainstalovaný. Stačí se zeptat.“ | prázdná stránka Metriky, otevírá se chat |
| A06 | „Radar sám našel všechny domény v clusteru.“ | Certifikáty, seznam nalezených domén |
| A08 | „Výpadek si vyzkoušejte dřív. Test stačí popsat.“ | klik na Nový test |

### 5. `anna-klidna.png`: klidný, uklidňující úsměv, ruce spojené před sebou

Vysvětluje, jak agent funguje, a uklidňuje, že nic nerozbije.

| # | Co říká | Co je vidět |
|---|---|---|
| A03 | „Agent projde konfiguraci, Prometheus i síťové toky. V clusteru nic nemění.“ | agent prověřuje |
| A09 | „Agent navrhne test na míru a jedním kliknutím ho spustíme.“ | návrh testu, Uložit, Spustit |

### 6. `anna-sebevedoma.png`: sebevědomý výraz, zdvižený ukazováček („tady je to“)

Vysvětluje příčinu. Je to aha moment, takže mluví jistě a s důrazem.

| # | Co říká | Co je vidět |
|---|---|---|
| A04 | „Provoz z Promethea zahazuje síťová politika, kterou nikdo ručně nepsal. Vytvořila ji bezpečnostní politika Kyverna pro platební služby.“ | odpověď agenta: Kyverno |
| A07 | „Certifikát je vystavený jen na payments.gphoenix.eu. A doména se sama přidala mezi sledované.“ | odpověď agenta, doména v tabulce |

### 7. `anna-radost.png`: široký vřelý úsměv, palec nahoru nebo tleskání

Raduje se s Janou, že našla, co hledala, a že všechno funguje.

| # | Co říká | Co je vidět |
|---|---|---|
| A10 | „Alert přišel a služby se samy obnovily. Výpadku by si někdo všiml.“ | výsledek testu: Alert přišel za 61 s |

### 8. `anna-hrda.png`: hrdá, sebevědomá, ruka v bok nebo ukazuje na logo

Reprezentuje produkt a tým, slogan a výsledky.

| # | Co říká | Co je vidět |
|---|---|---|
| A05 | „Cluster Radar. Slepé místo najde za vás.“ | titulní karta s logem |
| A11 | „Stihli jsme všechny tři moduly, i volitelnou řízenou poruchu, a nad nimi agenta na každé stránce.“ | Stav projektu: Hotovo |
| A12 | „Agent našel správnou příčinu ve dvanácti z dvanácti případů. Bez něj ve třech ze čtyř.“ | Stav projektu: graf |
| A15 | „Cluster Radar. Slepé místo najde za vás.“ | závěrečná karta |

### 9. `anna-premyslive.png`: zamyšlená, pohled vzhůru, ukazuje do dálky

Ohlíží se za tím, co se naučili, a dívá se dopředu.

| # | Co říká | Co je vidět |
|---|---|---|
| A13 | „Testování s uživateli rozhraní zjednodušilo: méně textu a tlačítko Zeptat se všude.“ | Stav projektu: Z testování s uživateli |
| A14 | „Příště: agent, který projde všechny vrstvy a zjistí, proč spolu dvě služby nekomunikují.“ | Stav projektu: Příště |

## Jana (správkyně e-shopu)

Jana prochází cestou od stresu přes překvapení k úlevě.

| Soubor | Výraz a póza | # | Co říká | Co je vidět |
|---|---|---|---|---|
| `jana-notebook.png` | soustředěná u notebooku, hrnek kávy | (předmluva B01–B02) | – | úvod, Anna ji představuje |
| `jana-stres.png` | vyděšená, ruce ve vlasech, pot na čele | J01 | „Zase! Zákazníci nemůžou zaplatit a z plateb nechodí žádná data.“ | Grafana: payments DOWN |
| | | J04 | „A teď web plateb hlásí chybu certifikátu!“ | chyba certifikátu v prohlížeči |
| `jana-pise.png` | odhodlaně píše na klávesnici, zamračená | J02 | „Proč nechodí metriky ze služby payments?“ | píše dotaz |
| | | J05 | „Proč pay.gphoenix.eu hází SSL chybu?“ | píše dotaz |
| | | J07 | „Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?“ | píše zadání testu |
| `jana-zaskocena.png` | velké oči, otevřená pusa, ruka u pusy | J03 | „Cože? Tak to by mě fakt nenapadlo.“ | odpověď s Kyvernem |
| `jana-smutna.png` | zklamaná, svěšená ramena, telefon v ruce | J06 | „Minulý měsíc spadly objednávky a nikdo si toho nevšiml. Volali až zákazníci.“ | prázdná stránka Porucha |
| `jana-ulevena.png` | úleva, úsměv, opřená v židli s kávou | J08 | „Konečně to víme dřív než zákazníci.“ | výsledek testu: Alert přišel |
