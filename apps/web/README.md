# web

Webové rozhraní Cluster Radaru (spec 50, 51): Přehled, Certifikáty (sledované domény), Metriky, Agent (chat),
Porucha, Scénáře, Nastavení. Na Certifikátech, Metrikách a Poruše otevře „Zeptat se“ boční chat s agentem `radar`
(spec 42) s kontextem stránky.
Jeden image: FastAPI vrací API na `/api/*` a sestavený React frontend na `/`. Vše je za HTTP Basic.

| Adresář | Co |
|---|---|
| `backend/` | Python 3.12, FastAPI, SQLite (`/data/radar.db`). Balíček `radar_web`. |
| `frontend/` | React 18 + Vite, bez UI knihovny. Tmavý motiv je výchozí, světlý jde přepnout. Ikony lucide-react. |
| `Dockerfile` | Node build frontendu → Python image. CI image jmenuje `web`. |

Design: boční panel s moduly, bez horní lišty. Každá stránka má jen nadpis, akce vpravo a výsledek; vysvětlení je
schované pod ikonou (i), detaily v rozbalovacích řádcích (progressive disclosure). Stav se ukazuje ikonou a barvou.
Barvy, písmo DM Sans a zaoblení podle mockupu Wopro Sales. Logo `frontend/public/logo.svg`: vlevo půlka kormidla
Kubernetes, vpravo půlka radaru.

## API

| Endpoint | Co dělá |
|---|---|
| `GET /api/cert/hosts` | `{"watched": [...], "discovered": [{"host", "kind", "namespace", "name", "watched"}], "discovery_error"}` (discovered z cert-check `GET /api/v1/targets`) |
| `POST /api/cert/hosts` `{"hosts": [...], "source": "manual\|discovered"}` | Přidá sledované domény (normalizuje `https://…/`, port `:8443`; neplatné jméno = 422) |
| `DELETE /api/cert/hosts/{host}` | Přestane doménu sledovat |
| `POST /api/runs/cert-check` | Zkontroluje sledované domény na pozadí, vrátí `run_id` (bez sledovaných 409). Hosty v clusteru přes cert-check `POST /api/v1/run {"hosts"}`, ostatní přes `POST /api/v1/check-host`; výsledek `findings[]` + `targets[]` s `certificate` |
| `GET /api/runs?module=cert-check`, `GET /api/runs/{id}` | Historie a detail běhu (doplněné `targets[]` podle spec 01) |
| `POST /api/chat` `{"page", "context", "message", "thread_id", "agent"}` | Dotaz do chatu, vrátí `{"id", "thread_id"}`. `page` = `certifikaty\|metriky\|porucha\|agent`, `agent` = `radar` (výchozí) nebo `scrape-investigator` („Proč?“ ve Sběru metrik). Agentovi jde `[kontext]` + `[dotaz]` (spec 42), navazující dotaz se stejným A2A `contextId` |
| `GET /api/chat/{id}` | Zpráva: jako `GET /api/investigations/{id}` + `thread_id`, `page`, `context`, `steps` (průběžné kroky) |
| `GET /api/chat?thread_id=…`, `GET /api/chat` | Zprávy vlákna, bez parametru seznam vláken (historie na stránce Agent) |
| `POST /api/investigations` `{"question": "..."}` | Pošle dotaz agentovi přes A2A (`message/send`) na pozadí, vrátí `id` |
| `GET /api/investigations`, `GET /api/investigations/{id}` | Stav, odpověď, diagnóza JSON (poslední blok ```json). Chaty jsou ve stejné tabulce (`page`, `thread_id`, `context_json`, `agent`) |
| `POST /api/runs/scrape-check` `{"services": "ns/svc
…"}` | Kontrola sběru metrik pro seznam služeb: pro každou volá scrape-check `POST /api/v1/check` (spec 30). Demo režim vrací výsledky podle tabulky ve spec 30. |
| `GET /api/overview` | Data pro Přehled (poslední kontrola, poslední diagnóza, aktivita) |
| `GET /api/status` | Dostupnost cert-check, agentů (`agent` = scrape-investigator, `radar`), scrape-check, chaos-check |
| `GET/PUT /api/settings` | Model agenta (zatím jen evidence), interval plánované kontroly sledovaných domén (0 = vypnuto), práh expirace |
| `GET /healthz` | Bez přihlášení (sondy) |
| `/api/docs` | OpenAPI |

UI se na běžící úlohy ptá každé 3 s.

## Proměnné prostředí

| Proměnná | Výchozí | Význam |
|---|---|---|
| `WEB_BASIC_AUTH_USERNAME`, `WEB_BASIC_AUTH_PASSWORD` | – | Přihlášení. Bez nich API vrací 503. V clusteru ze Secretu `web-basic-auth`. |
| `CERT_CHECK_URL` | `http://cert-check.cluster-radar.svc:8080` | |
| `CERT_CHECK_TIMEOUT_S` | `60` | |
| `SCRAPE_CHECK_URL` | `http://scrape-check.cluster-radar.svc:8080` | |
| `KAGENT_A2A_URL` | `http://kagent-controller.kagent.svc:8083/api/a2a/kagent/scrape-investigator` | Měřený agent: měření, „Proč?“ ve Sběru metrik |
| `KAGENT_RADAR_A2A_URL` | `http://kagent-controller.kagent.svc:8083/api/a2a/kagent/radar` | Agent `radar` pro chat (spec 42, 51) |
| `AGENT_TIMEOUT_S` | `400` | |
| `DB_PATH` | `./radar.db` | |
| `STATIC_DIR` | `src/radar_web/static` | Sestavený frontend (v image `/app/static`). |
| `RADAR_DEMO` | `0` | `1` = nevolá cert-check ani agenty, vrací ukázková data demo prostředí (spec 32: `shop/storefront`, `checkout/checkout`, `*.gphoenix.eu`) a naplní prázdnou DB. Chat odpovídá podle klíčových slov (6 dotazů ze spec 42 a další služby a domény). Sledované domény začínají prázdné. |

## Lokálně

```bash
cd apps/web/frontend && npm ci && npm run build
cd ../backend && RADAR_DEMO=1 STATIC_DIR=../frontend/dist \
  WEB_BASIC_AUTH_USERNAME=admin WEB_BASIC_AUTH_PASSWORD=demo uv run radar-web
# http://localhost:8080 (admin / demo)
```

Vývoj frontendu s hot reloadem: backend jako výše a `npm run dev` (Vite proxy `/api` → :8080).

Testy: `cd backend && uv run pytest`.

## Nasazení

1. Secret (jednou, ručně, není v Gitu):
   ```bash
   kubectl -n cluster-radar create secret generic web-basic-auth \
     --from-literal=username=admin --from-literal=password="$(openssl rand -base64 18)"
   ```
2. V `deploy/chart/values-web.yaml`: `components.webBackend.enabled: true` a `web.httpRoute.enabled: true`.
3. Commit, push, ArgoCD nasadí `cluster-radar-web`. Adresa `https://radar.gphoenix.eu`.

Web volá `kagent-controller.kagent:8083` a `cert-check.cluster-radar:8080`. Pokud v clusteru platí NetworkPolicy
default-deny, je potřeba povolit provoz z `cluster-radar/web-backend`.

## Co zatím chybí

- Model v Nastavení je jen evidence (agenta spravuje ArgoCD z Gitu).
- Plánovanou kontrolu sledovaných domén spouští web (interval z Nastavení, kontrola každou minutu, první po startu
  až za minutu). Vlastní plánovač cert-check (`CERT_CHECK_INTERVAL_S`) kontroluje dál celý cluster, web jeho běhy nevidí.
- Průběžné kroky agenta v chatu jsou jen v demo režimu; proti clusteru web volá `message/send` a kroky ukáže až
  s odpovědí (streamování `message/stream` zatím ne).
- U hostu v clusteru je certifikát v detailu, jen když ho cert-check vrátí v `targets[].certificate` běhu
  `POST /api/v1/run` (check-host ho vrací vždy).

## Měření agenta z webu

Testovací scénáře → Měření agenta. Stejné jako `scenarios/measure.py` (spec 31), ale bez přístupu do clusteru:
sada (dev / test / vše), 1–3 běhy, potvrzení s odhadem ceny, průběh, souhrn (správně, falešné nálezy, čas, cena)
a CSV ve sloupcích `measurement.csv`. Model se zjistí z Agent CR (`kagent.dev` agents a modelconfigs, jen `get`).
API: `GET /api/measurements/config`, `POST /api/measurements`, `GET /api/measurements[/{id}]`,
`POST /api/measurements/{id}/cancel`, `GET /api/measurements/{id}/csv`. Běží vždy jen jedno měření (jinak 409).
