# web

Webové rozhraní Cluster Radaru (spec 50): Přehled, modul Certifikáty, modul Diagnostika metrik (AI agent), Nastavení.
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
| `POST /api/runs/cert-check` | Spustí cert-check (`POST /api/v1/run`) na pozadí, vrátí `run_id` |
| `GET /api/runs?module=cert-check`, `GET /api/runs/{id}` | Historie a detail běhu (doplněné `targets[]` podle spec 01) |
| `POST /api/investigations` `{"question": "..."}` | Pošle dotaz agentovi přes A2A (`message/send`) na pozadí, vrátí `id` |
| `GET /api/investigations`, `GET /api/investigations/{id}` | Stav, odpověď, diagnóza JSON (poslední blok ```json) |
| `POST /api/runs/scrape-check` `{"services": "ns/svc
…"}` | Kontrola sběru metrik pro seznam služeb: pro každou volá scrape-check `POST /api/v1/check` (spec 30). Demo režim vrací výsledky podle tabulky ve spec 30. |
| `GET /api/overview` | Data pro Přehled (poslední kontrola, poslední diagnóza, aktivita) |
| `GET /api/status` | Dostupnost cert-check a agenta |
| `GET/PUT /api/settings` | Model agenta (zatím jen evidence), interval kontroly, práh expirace |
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
| `KAGENT_A2A_URL` | `http://kagent-controller.kagent.svc:8083/api/a2a/kagent/scrape-investigator` | |
| `AGENT_TIMEOUT_S` | `400` | |
| `DB_PATH` | `./radar.db` | |
| `STATIC_DIR` | `src/radar_web/static` | Sestavený frontend (v image `/app/static`). |
| `RADAR_DEMO` | `0` | `1` = nevolá cert-check ani agenta, vrací ukázková data a naplní prázdnou DB. |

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

- Model v Nastavení je jen evidence (agenta spravuje ArgoCD z Gitu). Interval kontroly se zatím nepropisuje do cert-check.
- Plánované kontroly dělá cert-check sám (`CERT_CHECK_INTERVAL_S`), web vidí jen běhy spuštěné přes web.

## Měření agenta z webu

Testovací scénáře → Měření agenta. Stejné jako `scenarios/measure.py` (spec 31), ale bez přístupu do clusteru:
sada (dev / test / vše), 1–3 běhy, potvrzení s odhadem ceny, průběh, souhrn (správně, falešné nálezy, čas, cena)
a CSV ve sloupcích `measurement.csv`. Model se zjistí z Agent CR (`kagent.dev` agents a modelconfigs, jen `get`).
API: `GET /api/measurements/config`, `POST /api/measurements`, `GET /api/measurements[/{id}]`,
`POST /api/measurements/{id}/cancel`, `GET /api/measurements/{id}/csv`. Běží vždy jen jedno měření (jinak 409).
