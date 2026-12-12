# 51 – Chat s agentem a sledované domény ve webu

**Osoba:** Jakub · **Aplikace:** `apps/web` (rozšíření spec 50)

## Chat

Každá stránka modulu (Certifikáty, Metriky, Porucha) má v hlavičce tlačítko **Zeptat se**, které otevře boční panel
s chatem. Stránka Agent je chat přes celou šířku (historie vlevo zůstává). Panel posílá dotaz s kontextem stránky
(spec 42) agentovi `radar`.

Backend:
- `POST /api/chat` `{"page": "certifikaty", "context": {...}, "message": "...", "thread_id": null}` → `{"id", "thread_id"}`.
  Nový `thread_id` při prvním dotazu, navazující dotazy ho posílají a backend předá agentovi stejný A2A `contextId`.
- `GET /api/chat/{id}` → stejný tvar jako `GET /api/investigations/{id}` (`status`, `answer`, `diagnosis`, `steps`,
  `tool_calls`, `duration_s`, `model`) + `thread_id`, `page`.
- `GET /api/chat?thread_id=…` → zprávy vlákna. Uložení v tabulce `investigations` (sloupce `page`, `thread_id`,
  `context_json`, `agent`), takže historie na stránce Agent ukazuje i chaty.
- `KAGENT_RADAR_A2A_URL` (výchozí `…/api/a2a/kagent/radar`). Tlačítko „Proč?“ u služby ve Sběru metrik volá dál
  `scrape-investigator` (měřený agent).
- Demo režim: odpovědi podle klíčových slov z demo prostředí (spec 32), aby šel celý tok proklikat bez clusteru.

Frontend: `AgentChat` (`src/chat.jsx`): bublina dotazu, během běhu animace a průběžné kroky, odpověď = text + karta
diagnózy (příčina, jistota, doporučení, kroky rozbalitelné). Příklady dotazů podle stránky jako čipy.

## Sledované domény (Certifikáty)

- Tabulka `watched_hosts` (`host`, `port`, `source` = `manual|discovered`, `added_at`).
- `GET /api/cert/hosts` → `{"watched": [...], "discovered": [{"host", "kind", "namespace", "name", "watched": bool}]}`
  (discovered z cert-check `GET /api/v1/targets`).
- `POST /api/cert/hosts` `{"hosts": ["a", "b"], "source": "manual|discovered"}`, `DELETE /api/cert/hosts/{host}`.
- `POST /api/runs/cert-check` kontroluje jen sledované hosty: hosty v clusteru přes `POST /api/v1/run {"hosts": [...]}`,
  ostatní přes `POST /api/v1/check-host`. Výsledek ve stejném tvaru `targets[]` + `findings[]` + `certificate` u hostu.
- Plánovaná kontrola (Nastavení) kontroluje taky jen sledované. Prázdný seznam = nic se nekontroluje.

UI: na začátku prázdný stav „Zatím nesledujete žádnou doménu“ s polem pro doménu a panelem **Nalezeno v clusteru (N)**
se zaškrtávátky a tlačítky „Přidat vybrané“ / „Přidat vše“. U sledovaného hostu odebrání (ikona). Detail řádku ukáže
certifikát (vydavatel, SAN, platnost).

## Ukázková data a názvy

Demo režim, výchozí seznam služeb ve Sběru metrik, Scénáře a Přehled používají demo prostředí (spec 32):
`shop/storefront`, `checkout/checkout`, `shop.gphoenix.eu` … Scénáře mají záložky **Demo prostředí** (výchozí) a
**Měřicí sada** (S00–S10, C00–C07).
