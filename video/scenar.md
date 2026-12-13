# Scénář a dabing videa (asi 1:30)

Dva hlasy (klony z `nahravka-hlasu.md`):
- **PETRA**: správkyně e-shopu Pražírna, uživatelka. Mluví přirozeně, je ve stresu, nakonec se jí uleví.
- **PRŮVODKYNĚ**: představuje Cluster Radar. Klidně, věcně, sebejistě.

Obraz = klipy z `record.mjs` ve `video/out/`. Sloupec **Zdroj** jsou sekundy v původním klipu, **Čas** je výsledné
video po střihu. Repliky jsou napsané tak, aby se do daného úseku vešly (asi 2,5 slova za sekundu). Když je replika
delší než obraz, podrž poslední snímek (freeze) nebo zpomal, ne naopak.

V ElevenLabs generuj každou repliku zvlášť (snadný střih). U PETRY nastav vyšší Style/expresivitu, u PRŮVODKYNĚ
vyšší Stability. Mezi replikami nech ve střihu 0,2–0,4 s ticha.

## Scéna 1: Metriky (klip `metriky.webm`, 43 s → asi 27 s)

| Čas | Zdroj | Obraz | Kdo | Text | Střih |
|---|---|---|---|---|---|
| 0:00–0:04 | 3–7 | Grafana „Pražírna – služby“, `shop/reviews`, velké „No data“ | PETRA | „Služba reviews: No data. Proč mi zase nechodí metriky?“ | začni rovnou tady (0–3 s je černo) |
| 0:04–0:09 | 7–12 | kurzor přejíždí prázdné panely | PRŮVODKYNĚ | „Cesta metrik se může přerušit na osmi místech. Hledat ručně znamená desítky minut v konfiguraci.“ | |
| 0:09–0:12 | 12–16 | Cluster Radar, stránka Agent, nové vlákno | PRŮVODKYNĚ | „S Cluster Radarem se prostě zeptáte.“ | |
| 0:12–0:16 | 17–27 | psaní dotazu | PETRA | „Nefungují mi metriky ze služby reviews. Proč?“ | zrychlit 2,5× |
| 0:16–0:20 | 27–36 | agent prověřuje | PRŮVODKYNĚ | „Agent projde stejné kroky jako zkušený admin. V clusteru nic nemění, jen čte.“ | zrychlit 2,5× |
| 0:20–0:25 | 36–41 | odpověď: věta, problémy, údaje o službě, doporučení | PRŮVODKYNĚ | „ServiceMonitor hledá aplikaci review, ale služba se jmenuje reviews. Chybí jedno písmenko.“ | |
| 0:25–0:27 | 41–43 | odpověď (podrž) | PETRA | „Aha! Takže stačí opravit jeden řádek.“ | freeze, když nestačí |

## Scéna 2: Certifikát (klip `certifikat.webm`, 33 s → asi 24 s)

| Čas | Zdroj | Obraz | Kdo | Text | Střih |
|---|---|---|---|---|---|
| 0:27–0:31 | 0–5 | prohlížeč: „Your connection is not private“ na pay.gphoenix.eu | PETRA | „A teď nefungují platby! Prohlížeč hlásí chybu certifikátu.“ | |
| 0:31–0:36 | 6–12 | Certifikáty, seznam domén nalezených v clusteru | PRŮVODKYNĚ | „Cluster Radar sám našel všechny HTTPS domény v clusteru. Nic nemusíte vypisovat ručně.“ | |
| 0:36–0:39 | 12–16 | otevře se chat, psaní dotazu | PETRA | „Proč pay.gphoenix.eu hází SSL chybu?“ | |
| 0:39–0:42 | 16–27 | agent prověřuje | PRŮVODKYNĚ | „Agent zkontroluje certifikát přímo na serveru. Tajné klíče přitom nikdy nevidí.“ | zrychlit 3× |
| 0:42–0:48 | 27–33 | odpověď agenta | PRŮVODKYNĚ | „Certifikát je vystavený jen na payments.gphoenix.eu, ne na pay. A víme přesně, který opravit.“ | |
| 0:48–0:51 | 33 | odpověď (podrž) | PETRA | „To by mě nenapadlo ani za hodinu.“ | freeze |

## Scéna 3: Řízená porucha (klip `porucha.webm`, 99 s → asi 30 s)

| Čas | Zdroj | Obraz | Kdo | Text | Střih |
|---|---|---|---|---|---|
| 0:51–0:57 | 0–5 | stránka Porucha, poslední test „Alert přišel za 61 s“ | PETRA | „Minulý měsíc nám vypadla služba a nikdo si toho nevšiml. Volali nám až zákazníci.“ | zpomalit nebo freeze na 6 s |
| 0:57–1:00 | 5–7 | klik na „Nový test“, otevře se chat | PRŮVODKYNĚ | „Výpadek si vyzkoušejte dřív, než přijde doopravdy.“ | |
| 1:00–1:04 | 7–13 | psaní dotazu | PETRA | „Otestuj výpadek storefrontu a orders-api najednou. Všimneme si toho?“ | zrychlit 1,5× |
| 1:04–1:09 | 13–89 | agent prověřuje | PRŮVODKYNĚ | „Agent zjistí, kde smí test běžet a které alerty služby hlídají. Pak navrhne test na míru.“ | **vystřihnout**: nech 2 s na začátku a 2 s před odpovědí, nebo zrychlit asi 15× |
| 1:09–1:16 | 89–96 | návrh testu: „Výpadek storefront“, PodChaos, 2 min, alert PrazirnaServiceDown | PRŮVODKYNĚ | „Výpadek storefrontu na dvě minuty, čekáme alert PrazirnaServiceDown. Pro orders-api doporučí druhý test zvlášť.“ | |
| 1:16–1:21 | 96–99 | kurzor na „Spustit“ | PRŮVODKYNĚ | „Spustíte ho jedním kliknutím a hned víte, jestli by alert opravdu přišel.“ | freeze na tlačítku |
| 1:21–1:23 | 99 | (podrž) | PETRA | „Konečně to budeme vědět dřív než zákazníci.“ | |

## Závěr (asi 1:23–1:32)

| Čas | Obraz | Kdo | Text |
|---|---|---|---|
| 1:23–1:29 | statický snímek: Přehled Cluster Radaru, nebo logo | PRŮVODKYNĚ | „Na scénářích se známou příčinou našel agent správnou odpověď ve dvanácti z dvanácti případů, v průměru za patnáct sekund.“ |
| 1:29–1:32 | logo a název | PRŮVODKYNĚ | „Cluster Radar. Příčinu najde za vás.“ |

Volitelně (pokud zadání chce architekturu a srovnání, asi 20 s navíc, jen PRŮVODKYNĚ nad statickými snímky):
- schéma z README: „Deterministické kontroly řeknou kde, AI agent řekne proč. Agent má jen práva ke čtení a nikdy nevidí Secrety.“
- srovnání: „Ručně desítky minut, obecný chatbot bez přístupu jen hádá, Cluster Radar odpoví s důkazem za patnáct sekund a data zůstávají v clusteru.“
