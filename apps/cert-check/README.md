# cert-check

Modul 1 Cluster Radaru – kontrola certifikátů. Spec: `docs/specs/20-kontrola-certifikatu.md`, výstup podle `docs/specs/01-kontrakt-nalez.md`.

Pro každý TLS host z Ingress a Gateway API (HTTPRoute) provede 5 kontrol v pevném pořadí:
`secret_present` → `secret_validity` → `dns_resolve` → `tls_match` → `http_reachable`.
Navíc CC6 `alert_present`: existuje v Prometheu alert na vypršení certifikátu a má pro host data?
Bez AI. V clusteru nic nemění. Z Secretu čte jen `tls.crt`, nikdy `tls.key`, obsah certifikátu neloguje.
Pozn.: Kubernetes API neumí vrátit jen jeden klíč Secretu. `read_namespaced_secret` proto načte do paměti celý Secret
(včetně `tls.key`); kód z něj okamžitě vezme jen `data["tls.crt"]` a objekt zahodí. Klíč se nikam nepředává ani neloguje.

- Port `8080`: HTTP API, `/metrics` a MCP `/mcp` v jednom procesu (i s plánovačem), viz níže.
- CLI: `cert-check run [--namespace X] [--compact]` → JSON běhu na stdout, logy na stderr. Exit `0` = běh proběhl (bez ohledu na nálezy), `2` = běh nešel provést (např. chybí RBAC).
- Logy: 1 řádek = 1 JSON objekt (server na stdout).

## HTTP API (port 8080)

| Metoda a cesta | Tělo | Odpověď |
|---|---|---|
| `POST /api/v1/run` | `{"namespace": null, "hosts": null}` (obojí volitelné, prázdné tělo = vše) | JSON běhu (spec 01). `hosts` = jen cíle s těmito hosty (wildcard `*.a.cz` povolen, max 1000). |
| `GET /api/v1/targets` | – | `{"targets": [{"kind", "namespace", "name", "host"}]}`: hosty z Ingress a Gateway, 1 položka na objekt + host, seřazeno podle hostu. Bez jmen Secretů. |
| `POST /api/v1/check-host` | `{"host": "shop.example.cz", "port": 443}` (`port` volitelný) | JSON běhu pro jeden host + `certificate` (spec 21, viz níže). |
| `GET /healthz` | – | `ok` |
| `GET /metrics` | – | Prometheus metriky posledního celého běhu |
| `/mcp` | MCP streamable HTTP | nástroje níže |

Chyby: `400 {"error": …}` = špatný vstup (tělo není JSON objekt, `namespace` není jméno namespace, `host` není DNS
jméno podle RFC 1123 nebo je delší než 253 znaků, `port` není celé číslo 1–65535, `hosts` není seznam DNS jmen).
`500 {"error": …}` = nešlo načíst cíle (např. chybí RBAC).

**`check-host`** (spec 21):
- Host je mezi cíli v clusteru → CC1–CC6 pro každý cíl s tímto hostem (víc cílů = víc položek v `targets[]`).
  Když přesný host v clusteru není, ale pokrývá ho wildcard cíl (`*.example.cz`), zkontroluje se tento cíl
  s konkrétním hostem.
- Host není v clusteru → `target` = `{"kind": "External", "namespace": "", "name": <host>, "host": <host>}` a jen
  síťové kontroly: `dns_resolve`; `tls_match` = server vrací pro host platný certifikát (host v SAN, platí podle
  dat, bez porovnání se Secretem a bez ověření řetězce); `secret_validity` = dny do vypršení certifikátu serveru
  (stejné prahy jako CC2, evidence `source: tls`); `http_reachable`. `secret_present` a `alert_present` = `skip`
  a do „x/y prošlo“ se nepočítají. Handshake selže → `secret_validity` `skip`.
- `port` platí pro TLS handshake i HTTP (CC4, CC5). Běží mimo zámek běhů a nemění `/metrics`.
- `certificate` = certifikát, který vrátil server (`source: server`). Když se na server nedostal (DNS, CC1 fail),
  leaf ze Secretu (`source: secret`), jinak `null`. Jen veřejná pole:

```json
{"subject": "CN=shop.gphoenix.eu", "issuer": "CN=R11,O=Let's Encrypt,C=US", "san": ["shop.gphoenix.eu"],
 "not_before": "2026-12-01T00:00:00Z", "not_after": "2027-03-01T00:00:00Z", "days_left": 79,
 "serial": "4A3F…", "sha256": "AB12…", "self_signed": false, "source": "server"}
```

`serial` a `sha256` jsou hex velkými písmeny (`sha256` bez prefixu `sha256=`, který používá evidence).
Nikdy PEM, privátní klíč, `data` Secretu ani tokeny (hlídá test `test_tools_spec21.py`).

## MCP nástroje (`/mcp`, streamable HTTP, FastMCP)

Pro agenta `radar` (spec 42). Kagent `RemoteMCPServer` → `http://cert-check.cluster-radar.svc:8080/mcp`.

| Nástroj | Parametry | Vrací |
|---|---|---|
| `cert_list_targets` | – | jako `GET /api/v1/targets` |
| `cert_check_host` | `host: str, port: int = 443` | jako `POST /api/v1/check-host` |
| `cert_check_cluster` | `namespace: str \| None = None` | jako `POST /api/v1/run` (evidence max 2000 znaků; celý běh aktualizuje `/metrics`) |

Špatný vstup nebo chyba načtení cílů → `{"error": "…"}` místo výsledku. Nástroje nic nemění a nevracejí tajná data.

## Proměnné prostředí

| Proměnná | Výchozí | Význam |
|---|---|---|
| `CERT_CHECK_RESOLVE` | – | `host1=172.18.0.10,host2=172.18.0.11`. Nahradí DNS pro uvedené hosty (lokálně na kind). Ostatní hosty jdou přes DNS. |
| `CERT_CHECK_INTERVAL_S` | `3600` | Automatický běh po startu a pak každých N s. `0` = vypnuto. Bez něj by `/metrics` a alert nefungovaly, dokud někdo neklikne v UI. |
| `CERT_CHECK_TIMEOUT_S` | `5` | Timeout DNS, TLS handshake a HTTP (spec 20: 5 s). |
| `CERT_CHECK_CONCURRENCY` | `10` | Kolik cílů se kontroluje paralelně. |
| `PROMETHEUS_URL` | – | CC6 `alert_present`: Prometheus s pravidly alertů. Bez něj je CC6 `skip`. |
| `PORT` | `8080` | Port HTTP serveru. |

Kubernetes: v podu in-cluster config, jinak `~/.kube/config`.

## Chování, které spec přímo neříká

- **Výstup:** 5 nálezů na cíl (jeden na kontrolu, jako v příkladu `summary` ve spec 01). Celkový výsledek cíle a zpráva „3/5 prošlo. Pozor: …“ jsou zatím jen v logu (spec 01 pro ně nemá pole; návrh `targets[]` je ve spec 01). Počet dní do expirace je ve zprávě a evidence `secret_validity`.
- **Více IP:** CC4 a CC5 jdou na první adresu z CC3 (IPv4 přednostně).
- **Wildcard host** (`*.example.cz` v Ingress/listeneru): CC2 kontroluje SAN, CC3 `fail` (nejde přeložit), CC4 a CC5 `skip`.
- **Řetězec v `tls.crt`** (cert-manager): porovnává se leaf = první certifikát, který není CA.
- **Listener bez `hostname`:** hosty z HTTPRoute, jejichž `parentRefs` míří na Gateway (respektuje `sectionName` a `port`). HTTPRoute se čtou ze všech namespace.
- Přeskočeno: Ingress `tls` bez `secretName`, listener `Passthrough`, `certificateRefs` jiného druhu než Secret. Duplicitní dvojice host + Secret = 1 cíl.
- **Chyba při čtení objektů** (např. 403): běh selže (HTTP 500 / exit 2). Neúplný seznam cílů by skryl problém. Chybějící CRD Gateway API (404) = žádné Gateway cíle.
- **`/metrics`** ukazuje jen poslední *celý* běh (bez `namespace`). Smazaný host z metrik zmizí. Pokud jeden host používá víc Secretů, `check_status` ukazuje nejhorší stav.
- Běhy jdou za sebou (zámek). Běh trvá zhruba `počet_cílů / 10 × (až 15 s)` v nejhorším případě. **Volající (web backend) musí mít timeout aspoň 60 s.**

## Metriky

```
clusterradar_cert_not_after_timestamp_seconds{namespace,secret,host}
clusterradar_cert_check_status{host,check}          # 0 pass, 1 warn, 2 fail, 3 error, 4 skip
clusterradar_cert_check_last_run_timestamp_seconds  # 0 = zatím žádný běh
clusterradar_cert_check_last_run_duration_seconds
```

Alerty: `deploy/prometheusrule.yaml` (`ClusterRadarCertExpiring` < 7 dní critical, `ClusterRadarCertExpiringSoon` 7–30 dní warning).

**Pro chart (Jakub):**
- PrometheusRule i ServiceMonitor potřebují label `release: kps`, jinak je kps ignoruje.
- ServiceMonitor musí mít `honorLabels: true`. Jinak Prometheus přejmenuje náš label `namespace` (namespace Secretu) na `exported_namespace`.
- 1 replika (plánovač běží v procesu).

## RBAC

| apiGroup | resource | verbs |
|---|---|---|
| `networking.k8s.io` | `ingresses` | `get`, `list` |
| `gateway.networking.k8s.io` | `gateways`, `httproutes` | `get`, `list` |
| `""` | `secrets` | `get` |

ClusterRole (cíle i HTTPRoute se čtou ze všech namespace). U `secrets` stačí `get`: kód nikdy nevypisuje všechny Secrety. Spec 20 uvádí i `list`; bez něj aplikace nemůže projít všechny Secrety v clusteru.

Síť: egress na kube-apiserver, DNS a na veřejné adresy hostů port 443.

## Lokálně

Doporučeno ve WSL2 (Ubuntu), ne ve Windows: skripty jsou bash a potřebují LF konce řádků.

```bash
cd apps/cert-check
uv run --frozen pytest               # unit testy včetně T1–T9, bez clusteru
uv run --frozen cert-check run       # proti aktuálnímu kubeconfigu
CERT_CHECK_INTERVAL_S=0 uv run --frozen cert-check serve   # API na :8080
```

## Testy

```bash
cd apps/cert-check && uv run --frozen pytest
```

Unit testy nepotřebují cluster. Certifikáty se generují při každém běhu (nic se necommituje, nic nevyprší). T1–T9 běží proti lokálnímu TLS serveru. `test_gen_certs.py` pouští i `tests/gen-certs.sh` (potřebuje bash + openssl). Ve Windows se přeskočí (Git Bash/WSL z Windows
cesty nefungují spolehlivě), spouštěj ho v Linuxu nebo ve WSL2.

T1–T9 na kind (spec 20, vyžaduje `hack/kind/up.sh`, Gateway s adresou, docker, kind, kubectl):

```bash
bash apps/cert-check/tests/e2e/run.sh           # KEEP=1 nechá namespace cc-test pro ladění
```

Skript vytvoří namespace `cc-test`: certifikáty z `gen-certs.sh`, Gateway s listenery T1–T5 a T9, Ingress pro T6–T8, podinfo jako backend, nginx s jiným certifikátem pro T7, Service bez endpointů pro T9. Pak sestaví image, nahraje ho do kind, spustí `cert-check run` jako Job a porovná výsledek s tabulkou v `tests/expected.py`.

## Příklad výstupu

```json
{
  "run_id": "7c1f…",
  "module": "cert-check",
  "started_at": "2026-11-20T10:00:00Z",
  "finished_at": "2026-11-20T10:00:01Z",
  "summary": {"pass": 4, "warn": 1, "fail": 0, "error": 0, "skip": 0},
  "findings": [
    {
      "module": "cert-check",
      "check": "secret_validity",
      "status": "warn",
      "confidence": "high",
      "target": {"kind": "Gateway", "namespace": "cc-test", "name": "cc-test", "host": "t2.cert-check.test"},
      "message": "Certifikát vyprší za 19 dní (2026-12-07T14:36:16Z).",
      "evidence": [{"source": "k8s", "query": "secret cc-test/t2-tls tls.crt notAfter, SAN",
                    "result": "notAfter=2026-12-07T14:36:16Z, days_left=19, SAN=t2.cert-check.test"}]
    }
  ]
}
```

## Image

```bash
docker build -t cert-check:local apps/cert-check
```

Python 3.12, uv, non-root (uid 10001), `CMD ["cert-check", "serve"]`.
