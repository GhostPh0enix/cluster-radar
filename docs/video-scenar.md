# Scénář videa (3–4 min)

Názvy služeb a domén podle demo prostředí (spec 32): e-shop Pražírna.

Pravidla ze zadání: žádné intro animace, žádné přihlašování a načítání (vystřihnout), u každého kliknutí říct, co to
uživateli ušetří, ne jak se jmenuje tlačítko. Nejdřív hodnota, architektura až na konci. Označit, co je živě a co prototyp.

Divák: člověk, který zná Kubernetes. Wow efekt: „tohle bych chtěl dělat svýma rukama a trvalo by mi to hodinu“.

## 0:00–0:30 Problém a výsledek

**Obraz:** 15s sestřih před/po. Vlevo Grafana, panel „No data“, terminál s `kubectl get servicemonitor`,
`kubectl describe`, Prometheus targets. Vpravo Cluster Radar: otázka → za 20 s odpověď „NetworkPolicy zahazuje
provoz z Promethea“ s důkazem z Hubble.

**Hlas:**
> „Cluster Radar je asistent pro správce Kubernetes. Když ze služby přestanou chodit metriky nebo začne padat
> HTTPS, najde příčinu i s důkazem za půl minuty. Dnes to znamená hodinu prohledávání YAMLů a dashboardů.“

## 0:30–0:50 Kdo a proč teď

**Obraz:** Grafana dashboard služby, vybírám v proměnné `service` … `checkout/checkout` → prázdné grafy.

**Hlas:**
> „Petr se stará o Kubernetes e-shopu Pražírna. Ráno otevře dashboard a u jedné služby nic. Neví, jestli aplikace spadla,
> nebo jen nesbíráme metriky. Cesta dat má osm míst, kde se může zlomit: Service, endpointy, ServiceMonitor,
> label pro Prometheus, port, target, síť, data.“
> „Proč teď: jazykové modely umí spolehlivě volat nástroje přes MCP a eBPF (Cilium Hubble) ukáže, jestli síť
> paket zahodila. Spojení obojího dává odpověď s důkazem, ne odhad. A stojí to korunu na dotaz.“

## 0:50–2:00 Hero case: metriky (Vstup → Magie → Výsledek)

1. **Vstup.** Radar → Metriky: služba checkout svítí červeně, první problém „Target je down“.
   > „Deterministická kontrola mi za sekundu řekne, KDE se cesta láme. Ne proč.“
2. **Magie.** Klik „Proč?“ (nebo chat: „proč checkout nedává metriky?“). Kroky agenta naběhnou živě:
   ServiceMonitor v pořádku → Prometheus `up = 0` → Hubble: 12× DROPPED, POLICY_DENIED → NetworkPolicy
   `allow-from-shop`.
   > „Agent jde stejnou cestou jako zkušený admin, jen místo dvaceti příkazů to udělá sám. A v clusteru nic nemění,
   > má jen práva ke čtení.“
3. **Výsledek.** Příčina, jistota „vysoká“, doporučení „přidat do politiky allow-from-shop namespace monitoring“.
   > „Mám příčinu, důkaz i opravu. Ušetřil jsem hodinu.“

**Aha moment (zpomalit):** služba payments (namespace s `compliance: pci`). V Prometheu vypadá stejně jako timeout i jako ruční NetworkPolicy. Agent
z Hubble a labelů pozná, že politiku vygenerovalo **Kyverno**.
> „Tady by běžná pravidla selhala. Naše porovnání bez agenta tenhle případ netrefí, agent ano.“

## 2:00–2:40 Certifikáty a chat

1. Certifikáty: prázdný seznam → „Nalezeno v clusteru: 8“ (shop, pay, logs, status, …) → Přidat vše. Jeden host červeně, jeden „vyprší za 10 dní“.
   > „Po instalaci Radar sám najde všechny HTTPS hosty z Ingressů a Gateway. Nic nepíšu ručně.“
2. Chat: „Proč logs.gphoenix.eu hází SSL chybu?“ (Loki ingest v logu hlásí x509) → agent zavolá kontrolu hostu → „Secret v Ingressu je platný, ale
   Gateway na tomhle hostu vrací jiný certifikát.“
   > „Klasická past: certifikát je v pořádku, a stejně to nefunguje. Agent to rozliší, aniž by viděl jediný Secret.“

## 2:40–3:10 Řízená porucha

Chat na stránce Porucha: „Otestuj, jestli si všimneme, když spadne aplikace.“ → agent navrhne test (PodChaos, 3 min,
čekáme alert TargetDown) → Spustit (střih) → „Alert přišel za 74 s, služba se obnovila.“
Pak K4: CPU na 100 % → „Alert nepřišel: slepé místo, na saturaci CPU nemáte pravidlo.“
> „Místo čekání na skutečný výpadek si alerting vyzkouším za pět minut a vím, kde jsem slepý.“

(Pokud F2 nebude hotové: spustit hotový scénář K1/K4, agent jen vysvětlí výsledek. Říct „návrh testu agentem je prototyp“.)

## 3:10–3:40 Jak to funguje, co je hotové

**Obraz:** schéma z README (web → agent → nástroje: Kubernetes, Prometheus, Hubble, scrape-check, cert-check;
Claude přes API). Tabulka „Živě / Prototyp“.
> „Deterministické kontroly řeknou kde, AI agent řekne proč. Agent nikdy nedostane Secret ani právo zápisu.“

Srovnání (jedna obrazovka):
| | Ručně (kubectl + Grafana) | ChatGPT bez přístupu | Enterprise (Datadog, Komodor) | Cluster Radar |
|---|---|---|---|---|
| Čas na příčinu | desítky minut | odhad, bez důkazu | minuty | 15–40 s |
| Důkaz ze sítě (eBPF) | ručně Hubble | ne | částečně | ano |
| Data zůstávají v clusteru | ano | ne | ne (SaaS) | ano |
| Cena | čas admina | – | stovky USD/měsíc | ~0,01–0,10 USD na dotaz |

## 3:40–4:00 Validace a iterace

> „Měřili jsme na scénářích se známou příčinou, které agent nikdy neviděl: 12 z 12 správně, žádný falešný nález,
> 15 sekund a 6 centů na dotaz. Bez agenta 3 ze 4.“
> „Testovali jsme s N lidmi: …“ (doplnit z `docs/results/validace.md`, jedna citace)
> „Na základě zpětné vazby jsme zjednodušili rozhraní: místo textu jen výsledek, vysvětlení až na kliknutí.“

Konec: odkaz na repo, bez outra.

## Co natočit (checklist)

- [ ] Grafana dashboard „Pražírna – služby“, checkout „No data“ (F0)
- [ ] Terminál s ručním hledáním (krátký sestřih, zrychlit)
- [ ] Metriky → Proč? → kroky agenta (checkout), payments Kyverno
- [ ] Certifikáty: přidání nalezených, chat logs.gphoenix.eu, pay.gphoenix.eu (F1)
- [ ] Porucha K1 a K4 (případně návrh agentem, F2)
- [ ] Schéma architektury a tabulka srovnání
- [ ] Klip nebo citace z validace (F4)
