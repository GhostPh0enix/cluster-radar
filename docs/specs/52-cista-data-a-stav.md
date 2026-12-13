# 52 – Čistá data, sledované služby, přidání z chatu a Stav projektu

**Osoba:** Jakub · **Aplikace:** `apps/web` (rozšíření spec 50, 51)

Cíl: video ukáže web „od nuly“ očima běžného admina (prázdný přehled, první doména, první služba, dotaz agentovi)
a na konci stránku se stavem projektu. Ukázková data přitom zůstanou.

## 1. Profily dat (Ukázková / Čistá)

- Každý profil je samostatný SQLite soubor ve stejném adresáři jako `DB_PATH`: `radar.db` = `ukazka` (dosavadní
  data, výchozí), `radar-<jméno>.db` = další profily (`cista`).
- Aktivní profil je v souboru `active-profile` vedle DB, přežije restart.
- Za profil je všechno: běhy, chaty a vyšetřování, sledované domény a služby, uložené testy poruchy, měření,
  nastavení. Statické scénáře (stránka Scénáře) a builtin testy z chaos-check jsou stejné v obou.
- Demo režim (`RADAR_DEMO=1`) plní ukázkovými daty jen prázdný profil `ukazka`, čistý nikdy.
- Přepnutí vymění soubor v jediném objektu `Database` (`db.switch`). Všechny moduly, plánovač i vlákna na pozadí
  drží stejný objekt, takže zapisují do profilu, který je aktivní v okamžiku zápisu. Přepnout jde jen bez běžících
  úloh, takže se zápisy nepletou.
- API:
  - `GET /api/profile` → `{"active", "profiles": [{"name", "label", "active"}]}`
  - `PUT /api/profile {"name"}` přepne (nový profil = prázdný soubor). Když běží kontrola, dotaz na agenta nebo
    měření, vrací 409. Neplatné jméno 422.
  - `POST /api/profile/reset {"name": "cista", "confirm": false}` vyprázdní profil. Neaktivní se smaže hned,
    aktivní jen s `confirm: true` (jinak 409, běžící úloha 409). `ukazka` v demo režimu se po vyprázdnění znovu
    naplní, mimo demo ji vyprázdnit nejde (400, jsou v ní skutečná data).
- Úlohy, které zůstaly „running“ po restartu nebo v jiném profilu, se při startu a po přepnutí označí jako chyba.
- UI: Nastavení → karta **Data** s přepínačem „Ukázková | Čistá“ a tlačítkem „Vyprázdnit čistá data“ (potvrzení).
  V bočním panelu vedle „brno1 demo“ odznak „čistá data“, když není aktivní ukázková.

## 2. Sledované služby (Metriky)

- Tabulka `watched_services` (`namespace`, `service`, `source` = `manual|chat`, `added_at`), za profil.
  Starší DB bez tabulky převezme služby z poslední kontroly sběru metrik, demo seed sleduje služby demo prostředí.
- `GET /api/metrics/services` → `{"services": [...]}`, `POST /api/metrics/services {"services": ["ns/svc"], "source"}`
  (neplatné jméno 422, max 50), `DELETE /api/metrics/services/{namespace}/{service}`.
- `POST /api/runs/scrape-check` bez seznamu kontroluje sledované služby (žádná = 409). Jednorázový seznam
  `{"services": "ns/svc\n…"}` funguje dál.
- UI: prázdný stav „Zatím nesledujete žádnou službu“ s polem `namespace/service` a Přidat (přidání rovnou spustí
  kontrolu). Panel **Služby (N)** ukáže sledované služby s odebráním a čip „Měřicí sada S00–S10“.

## 3. Přidání do sledovaných z chatu

- Když odpověď agenta `radar` má `diagnosis.subject.host` a je ze stránky Certifikáty (nebo má `topic: certificates`
  kdekoli), web doménu přidá do sledovaných (`source: chat`) a spustí kontrolu sledovaných domén, aby měl řádek stav.
- Stejně pro `topic: metrics` se `subject.namespace` + `subject.name`: přidá službu a spustí kontrolu sběru metrik.
- Dělá to backend po dokončení odpovědi (funguje i se zavřeným panelem), ještě než zprávu označí jako hotovou.
  `GET /api/chat/{id}` vrací `auto_added: [{"kind": "host|service", "host" | "namespace", "service", "run_id",
  "watched"}]`; `watched` je false po „Vrátit“ (= `DELETE` sledovaného).
- Chat pod odpovědí ukáže „Přidáno do sledovaných domén: host · Vrátit“ (u služeb „sledovaných služeb“). Stránka
  Certifikáty / Metriky si po odpovědi načte seznam a počká na spuštěnou kontrolu.
- Demo odpovědi mají `subject` (6 dotazů ze spec 42, `reviews`, `pay.gphoenix.eu` i z kontextu stránky).

## 4. Stránka Stav projektu

Route `/stav`, v bočním panelu dole u Nastavení. Tři karty s krátkými body: **Hotovo** (3 moduly, kdo používá
agenta, agentní nadstavba, výsledky), **Z uživatelského testování** (co bylo → co je), **Do budoucna** (obecný
troubleshooting agentem přes vrstvy, streaming kroků, Helm chart s autodetekcí, odložené). Obsah je datová
struktura na začátku `src/pages/ProjectStatus.jsx`.
