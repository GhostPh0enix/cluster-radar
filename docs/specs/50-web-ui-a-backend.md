# 50 – Web UI a backend

**Osoba:** NEPŘIŘAZENO · **Aplikace:** `apps/web`

**Cíl:** Jedno webové rozhraní pro modul 1 a modul 2.

## Stack

| Část | Technologie | Adresář |
|---|---|---|
| Backend | Python 3.12, FastAPI | `apps/web/backend/` |
| Frontend | React, build přes Vite | `apps/web/frontend/` |

Jeden image. FastAPI vrací API na `/api/*` a sestavený frontend jako statické soubory na `/`.

## Backend

| Položka | Hodnota |
|---|---|
| Autentizace | HTTP Basic. Jméno a heslo ze Secretu `web-basic-auth`. |
| Úložiště | SQLite `/data/radar.db`, PVC 1 Gi |
| Veřejná adresa | `https://radar.<doména>` přes HTTPRoute |

| Endpoint | Co dělá |
|---|---|
| `POST /api/runs/cert-check` | Zavolá `cert-check` `POST /api/v1/run`, uloží běh, vrátí `run_id` |
| `GET /api/runs?module=cert-check` | Seznam běhů |
| `GET /api/runs/{id}` | Běh s nálezy |
| `POST /api/investigations` `{"question": "..."}` | Pošle dotaz agentovi přes A2A API Kagentu. Asynchronně. Vrátí `id`. |
| `GET /api/investigations/{id}` | Stav (`running`, `done`, `error`), text odpovědi, diagnóza JSON |
| `GET /healthz` | |

Agent běží až několik minut. UI se ptá na stav každé 3 s.

## UI

**Stránka Certifikáty:** tlačítko „Spustit kontrolu“. Tabulka: host | celkový stav | CC1–CC5 (ikony) | dní do expirace. Klik na řádek → evidence.

**Stránka Sběr metrik:** textové pole pro dotaz. Výsledek: `root_cause`, `confidence`, vysvětlení, kroky agenta. Pod tím historie dotazů.

## Náhradní řešení

Pokud nikdo nebude mít čas: agent se v demu ovládá přes Kagent UI. Modul 1 se v demu ukáže jako výstup CLI.

## Úkoly

- [x] Backend (endpointy, Basic auth, SQLite)
- [x] Volání agenta přes A2A (URL ověřena při měření, spec 31); proti clusteru z webu zatím netestováno
- [x] Stránka Certifikáty
- [x] Stránka Diagnostika metrik (dotaz na agenta)
- [x] Stránka Kontrola sběru metrik (seznam služeb → scrape-check)
- [x] Stránka Řízená porucha (spec 60), Testovací scénáře, Měření agenta
- [x] Dockerfile, README
- [x] Nasazení (Secret `web-basic-auth`, zapnout ve `values-web.yaml`) a test proti clusteru
