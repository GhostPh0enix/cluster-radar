# Demo video (Playwright)

Nahraje čtyři klipy ve Full HD s viditelným kurzorem a psaním do polí. Před nahráním přepne web na **čistá data**
(profil `cista`, vyprázdní ho), takže se všechno přidává až během videa. `CLEAN=0` přepnutí vynechá.
Zpět na ukázková data: Nastavení → Data → Ukázková.


| Klip | Soubor | Co ukazuje |
|---|---|---|
| uvod | `out/uvod.webm` | Prázdný Přehled hned po instalaci |
| metriky | `out/metriky.webm` | Grafana „Pražírna – služby“, služba `shop/reviews` bez dat, pak dotaz agentovi na stránce Agent |
| certifikat | `out/certifikat.webm` | Chyba certifikátu na `https://pay.gphoenix.eu`, pak Certifikáty a dotaz agentovi |
| porucha | `out/porucha.webm` | Porucha → Nový test, agent navrhne test výpadku služeb `storefront` a `orders-api` najednou (nic nespouští; řízená porucha je povolená jen v namespace s labelem `cluster-radar/chaos=allowed`) |

Texty pro hlasy a střih: [`scenar.md`](scenar.md).

## Příprava

1. Nasazená verze s krátkými odpověďmi agenta a dashboardem s „No data“ (commity `2baf768` a `59145fa`, push a ArgoCD).
2. Soubor `video/.env` (je v `.gitignore`, do Gitu ani do chatu nepatří):

   ```
   RADAR_USER=...
   RADAR_PASS=...
   GRAFANA_USER=...
   GRAFANA_PASS=...
   ```

   Volitelně jiné dotazy: `Q_METRICS`, `Q_CERT`, `Q_CHAOS`.

## Spuštění

Ve složce `video` (PowerShell):

```
docker run --rm --ipc=host --env-file .env -v "${PWD}:/work" -w /work -e HEADED=1 mcr.microsoft.com/playwright:v1.49.1-noble sh -c "npm install --no-audit --no-fund --silent && xvfb-run -a -s '-screen 0 1920x1080x24' node record.mjs all"
```

Místo `all` jde jeden nebo víc klipů: `uvod`, `metriky`, `certifikat`, `porucha` (oddělené čárkou).
`node selftest.mjs` ověří Docker, Playwright a kurzor bez přístupu k síti.

## Pozor na síť MUNI

Ochrana sítě e-INFRA zablokuje IP po opakovaných nebo neúspěšných spojeních (viz `CLAUDE.md`). Skript nic
neopakuje. Ostré nahrávání pouštěj jen párkrát a s pauzou, ne v cyklu.

Čekání na odpověď agenta (15 až 60 s) je ve videu celé. Při střihu ho zrychli nebo vystřihni.

## Grafické karty

`karty/uvod.html`, `karty/stav.html` (stav projektu, závěr), `karty/konec.html` → PNG 1920×1080 vedle nich.
Přegenerování (texty se mění v HTML):

```
docker run --rm -v "${PWD}\..:/work" -w /work/video mcr.microsoft.com/playwright:v1.49.1-noble sh -c "ln -sf /work/video/node_modules karty/node_modules && node karty/render.mjs; rm karty/node_modules"
```

## Složení finálního videa

Nahrávky hlasů do `Hlas/`: soubor začínající na `Jana` (nebo `Iana`) a na `Anna`, repliky v pořadí podle
`scenar.md` oddělené pauzou. Pak jen:

```
python slozit.py
```

Skript najde repliky podle ticha a ověří jejich počet proti `scenar.md`, každý záběr přizpůsobí délce repliky
(zrychlí čekání, podrží poslední snímek), mezi scénami udělá prolínačky a vyrenderuje `out/cluster-radar.mp4`
(1920×1080, 30 fps) v kontejneru `jrottenberg/ffmpeg:7.1-ubuntu`. Záběry a přechody jsou v `SCENES` ve `slozit.py`.
`python slozit.py --plan` jen spočítá délky.
