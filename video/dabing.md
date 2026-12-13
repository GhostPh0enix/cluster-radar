# Dabing: repliky po postavách

Pořadí ve videu a obraz: `scenar.md`. Každou repliku vygeneruj v ElevenLabs zvlášť a ulož jako `video/hlas/<číslo>.mp3`
(např. `P01.mp3`, `G14.mp3`). Bez úvodního a koncového ticha, jinak podle čísel poskládám zvuk s obrazem sám.

Nastavení: model Multilingual v2. PETRA vyšší Style (emoce), PRŮVODKYNĚ vyšší Stability (klid).

## PETRA (uživatelka) – 9 replik

- **P01** Služba reviews: No data. Proč mi zase nechodí metriky?
- **P02** Nefungují mi metriky ze služby reviews. Proč?
- **P03** Aha! Takže stačí opravit jeden řádek.
- **P04** A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.
- **P05** Proč pay.gphoenix.eu hází SSL chybu?
- **P06** To by mě nenapadlo ani za hodinu.
- **P07** Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.
- **P08** Otestuj výpadek storefrontu a orders-api najednou. Zjistíme to?
- **P09** Konečně to budeme vědět dřív než zákazníci.

## PRŮVODKYNĚ – 22 replik

- **G01** Cluster Radar. Asistent, který v Kubernetes najde příčinu problému za vás.
- **G02** Takhle vypadá hned po instalaci. Žádná data, nic nastaveného. Podívejme se, jak s ním začne úplně běžná správkyně.
- **G03** Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.
- **G04** V Radaru zatím nic nesledujeme. Nevadí, prostě se zeptáme.
- **G05** Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.
- **G06** ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.
- **G07** A službu si Radar rovnou přidal mezi sledované. Příště ji zkontroluje sám.
- **G08** Radar sám našel všechny HTTPS domény v clusteru. Ani tady nemusíme nic nastavovat.
- **G09** Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.
- **G10** Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. Víme přesně, co opravit.
- **G11** Doména se sama přidala mezi sledované. Až certifikát opravíte, Radar to pozná.
- **G12** Výpadek si vyzkoušejte dřív, než přijde doopravdy. Test nemusíte psát, stačí ho popsat.
- **G13** Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.
- **G14** Výpadek storefrontu na dvě minuty, čekáme alert PrazirnaServiceDown. Pro orders-api doporučí druhý test zvlášť.
- **G15** Test se uloží a spustíte ho kdykoli znovu, jedním kliknutím.
- **G16** Co jsme stihli: tři moduly. Kontrolu certifikátů, kontrolu sběru metrik a řízenou poruchu, která byla v plánu jen jako volitelná. Nad nimi celou agentní nadstavbu.
- **G17** Kontroly jsou deterministické a rychlé. Agent hledá příčinu: u metrik automaticky, u certifikátů a poruch na vyžádání v chatu. A navrhuje testy poruch.
- **G18** Na testovací sadě našel agent správnou příčinu ve dvanácti z dvanácti případů, bez agenta to bylo tři ze čtyř. Řízená porucha zachytila alert do minuty a odhalila slepé místo na zátěži procesoru.
- **G19** Uživatelské testování nám rozhraní hodně změnilo. Původně v něm bylo moc textu, teď vidíte jen výsledek. A agent byl schovaný na samostatné stránce, u problému se nedalo zeptat. To mátlo, proto je teď tlačítko Zeptat se všude a začít se dá úplně od nuly.
- **G20** Do budoucna chceme agenta pro obecný troubleshooting. Ne jen co spadlo, ale proč spolu dvě služby nekomunikují: projde DNS, síťové politiky, ingress, TLS i aplikaci, z obou směrů toku.
- **G21** Odložili jsme živý průběh kroků agenta, instalaci jedním příkazem a síťové poruchy, které na našem clusteru nejdou. Návod na nasazení do jiného clusteru už ale máme.
- **G22** Cluster Radar. Příčinu najde za vás.
