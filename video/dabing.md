# Dabing pro ElevenLabs

Dvě mluvčí, každá jedna nahrávka:
- **Jana** (uživatelka, správkyně e-shopu): vlož celý `elevenlabs-jana.txt` (9 replik), ulož jako `video/hlas/jana.mp3`.
- **Anna** (průvodkyně): vlož celý `elevenlabs-anna.txt` (22 replik), ulož jako `video/hlas/anna.mp3`.

V textech jsou tagy pro Eleven v3 (`[frustrated]`, `[relieved]`, …, nevyslovují se) a mezi replikami `[long pause]`.
Podle ticha nahrávku rozřežu na repliky a ověřím, že jich je přesně 9 a 22. Když model pauzu
vynechá, dej mezi repliky ručně delší pauzu nebo vygeneruj problematický úsek znovu.

Cizí slova a domény jsou v textech pro ElevenLabs napsané foneticky (např. „pej tečka gé fíniks tečka e u“,
„rivjůs“, „Pražírna servis daun“), ať je model vysloví česky správně. Obraz a pořadí ve videu: `scenar.md`.

## Pořadí replik (pro kontrolu)

### Jana
- **J01** Služba reviews: No data. Proč mi zase nechodí metriky?
- **J02** Nefungují mi metriky ze služby reviews. Proč?
- **J03** Aha! Takže stačí opravit jeden řádek.
- **J04** A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.
- **J05** Proč pay.gphoenix.eu hází SSL chybu?
- **J06** To by mě nenapadlo ani za hodinu.
- **J07** Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.
- **J08** Otestuj výpadek orders-api a order-worker najednou. Zjistíme to?
- **J09** Konečně to budeme vědět dřív než zákazníci.

### Anna
- **A01** Cluster Radar. Asistent, který v Kubernetes najde příčinu problému za vás.
- **A02** Takhle vypadá hned po instalaci. Žádná data, nic nastaveného. Podívejme se, jak s ním začne úplně běžná správkyně.
- **A03** Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.
- **A04** V Radaru zatím nic nesledujeme. Nevadí, prostě se zeptáme.
- **A05** Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.
- **A06** ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.
- **A07** A službu si Radar rovnou přidal mezi sledované. Příště ji zkontroluje sám.
- **A08** Radar sám našel všechny HTTPS domény v clusteru. Ani tady nemusíme nic nastavovat.
- **A09** Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.
- **A10** Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. Víme přesně, co opravit.
- **A11** Doména se sama přidala mezi sledované. Až certifikát opravíte, Radar to pozná.
- **A12** Výpadek si vyzkoušejte dřív, než přijde doopravdy. Test nemusíte psát, stačí ho popsat.
- **A13** Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.
- **A14** Výpadek obou služeb na dvě minuty. Hlídá je alert PrazirnaServiceDown, takže by měl přijít.
- **A15** Test se uloží a spustíte ho kdykoli znovu, jedním kliknutím.
- **A16** Co jsme stihli: tři moduly. Kontrolu certifikátů, kontrolu sběru metrik a řízenou poruchu, která byla v plánu jen jako volitelná. Nad nimi celou agentní nadstavbu.
- **A17** Kontroly jsou deterministické a rychlé. Agent hledá příčinu: u metrik automaticky, u certifikátů a poruch na vyžádání v chatu. A navrhuje testy poruch.
- **A18** Na testovací sadě našel agent správnou příčinu ve dvanácti z dvanácti případů, bez agenta to bylo tři ze čtyř. Řízená porucha zachytila alert do minuty a odhalila slepé místo na zátěži procesoru.
- **A19** Uživatelské testování nám rozhraní hodně změnilo. Původně v něm bylo moc textu, teď vidíte jen výsledek. A agent byl schovaný na samostatné stránce, u problému se nedalo zeptat. To mátlo, proto je teď tlačítko Zeptat se všude a začít se dá úplně od nuly.
- **A20** Do budoucna chceme agenta pro obecný troubleshooting. Ne jen co spadlo, ale proč spolu dvě služby nekomunikují: projde DNS, síťové politiky, ingress, TLS i aplikaci, z obou směrů toku.
- **A21** Odložili jsme živý průběh kroků agenta, instalaci jedním příkazem a síťové poruchy, které na našem clusteru nejdou. Návod na nasazení do jiného clusteru už ale máme.
- **A22** Cluster Radar. Příčinu najde za vás.
