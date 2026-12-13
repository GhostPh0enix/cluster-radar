# Dabing pro ElevenLabs

Dvě mluvčí, každá jedna nahrávka:
- **Jana** (uživatelka, správkyně e-shopu): vlož celý `elevenlabs-jana.txt` (8 replik), ulož jako `video/Hlas/Jana.mp3`.
- **Anna** (průvodkyně): vlož celý `elevenlabs-anna.txt` (15 replik), ulož jako `video/Hlas/Anna.mp3`.

V textech jsou tagy pro Eleven v3 (`[frustrated]`, `[relieved]`, …, nevyslovují se) a mezi replikami `[long pause]`.
Podle ticha nahrávku rozřežu na repliky a ověřím, že jich je přesně 8 a 15. Když model pauzu
vynechá, dej mezi repliky ručně delší pauzu nebo vygeneruj problematický úsek znovu.

Domény (pay.gphoenix.eu) zůstávají napsané normálně, foneticky jen zkratky a názvy služeb (es es el, orders ej pí áj). Obraz a pořadí ve videu: `scenar.md`.

## Pořadí replik (pro kontrolu)

### Jana
- **J01** Zase! Zákazníci nemůžou zaplatit a z plateb nechodí žádná data.
- **J02** Proč nechodí metriky ze služby payments?
- **J03** Cože? Tak to by mě fakt nenapadlo.
- **J04** A teď web plateb hlásí chybu certifikátu!
- **J05** Proč pay.gphoenix.eu hází SSL chybu?
- **J06** Minulý měsíc spadly objednávky a nikdo si toho nevšiml. Volali až zákazníci.
- **J07** Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?
- **J08** Konečně to víme dřív než zákazníci.

### Anna
- **A01** Konfigurace přitom vypadá v pořádku. Takové chyby se ručně hledají hodiny.
- **A02** Cluster Radar je čerstvě nainstalovaný. Stačí se zeptat.
- **A03** Agent projde konfiguraci, Prometheus i síťové toky. V clusteru nic nemění.
- **A04** Provoz z Promethea zahazuje síťová politika, kterou nikdo ručně nepsal. Vytvořila ji bezpečnostní politika Kyverna pro platební služby.
- **A05** Cluster Radar. Slepé místo najde za vás.
- **A06** Radar sám našel všechny domény v clusteru.
- **A07** Certifikát je vystavený jen na payments.gphoenix.eu. A doména se sama přidala mezi sledované.
- **A08** Výpadek si vyzkoušejte dřív. Test stačí popsat.
- **A09** Agent navrhne test na míru a jedním kliknutím ho spustíme.
- **A10** Alert přišel a služby se samy obnovily. Výpadku by si někdo všiml.
- **A11** Stihli jsme všechny tři moduly, i volitelnou řízenou poruchu, a nad nimi agenta na každé stránce.
- **A12** Agent našel správnou příčinu ve dvanácti z dvanácti případů. Bez něj ve třech ze čtyř.
- **A13** Testování s uživateli rozhraní zjednodušilo: méně textu a tlačítko Zeptat se všude.
- **A14** Příště: agent, který projde všechny vrstvy a zjistí, proč spolu dvě služby nekomunikují.
- **A15** Cluster Radar. Slepé místo najde za vás.
