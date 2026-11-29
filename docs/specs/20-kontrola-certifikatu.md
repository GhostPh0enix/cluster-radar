# 20 – Kontrola certifikátů

**Osoba:** Anna · **Aplikace:** `apps/cert-check`

**Cíl:** Pro každý TLS host v clusteru provést 5 kontrol. Říct, které neprošly.

## Zdroj cílů

| Objekt | Host | Secret |
|---|---|---|
| Ingress | `spec.tls[].hosts[]` | `spec.tls[].secretName` (namespace Ingressu) |
| Gateway, listener `protocol: HTTPS` | `listener.hostname` | `listener.tls.certificateRefs[]` (namespace z ref, jinak namespace Gateway) |

Listener bez `hostname`: použij `spec.hostnames` z HTTPRoute navázaných na listener.
1 dvojice host + Secret = 1 cíl.

## Kontroly

Pořadí je pevné. CC6 nezávisí na CC1–CC5. Bez `PROMETHEUS_URL` je `skip` a do „x/5 prošlo“ se nepočítá. Prometheus nedostupný = `error`.

Proposal: kontrola má ověřit i to, „že existuje alert na vypršení“. To dělá CC6.

| ID | Kontrola | pass | warn | fail |
|---|---|---|---|---|
| CC1 `secret_present` | Secret existuje, typ `kubernetes.io/tls`, `tls.crt` jde načíst | ano | – | ne |
| CC2 `secret_validity` | Dny do `notAfter`. Host je v SAN. | ≥ 30 dní a host v SAN | 7–29 dní | < 7 dní, vypršel, ještě neplatí (`notBefore` v budoucnu), nebo host není v SAN |
| CC3 `dns_resolve` | Překlad hostu přes DNS z podu | ≥ 1 IP | – | nepřeloží se |
| CC4 `tls_match` | TLS handshake na `IP:443`, SNI = host. SHA-256 otisk leaf certifikátu = otisk z `tls.crt`. | shoda | – | neshoda nebo handshake selže |
| CC5 `http_reachable` | `GET https://<host>/`, timeout 5 s, bez ověření řetězce | status < 500 | – | chyba spojení, timeout, status ≥ 500 |
| CC6 `alert_present` | Prometheus `/api/v1/rules`: alertovací pravidlo nad metrikou expirace (`clusterradar_cert_not_after_timestamp_seconds`, `x509_cert_not_after`, `certmanager_certificate_expiration_timestamp_seconds`, `probe_ssl_earliest_cert_expiry`). U našeho pravidla navíc série pro host. | pravidlo existuje a host má data (cizí pravidlo: pass, jistota medium) | naše pravidlo existuje, host zatím nemá data | žádné pravidlo na vypršení |

**Závislosti:** CC1 fail → CC2 a CC4 `skip`. CC3 fail → CC4 a CC5 `skip`.
**Výsledek cíle** = nejhorší status. `message`: „3/5 prošlo. Pozor: tls_match, http_reachable.“ Ve výstupu běhu v poli `targets[]` (spec 01) i se stavem každé kontroly (`checks`).
**Evidence** u CC4: otisk ze serveru, otisk ze Secretu, `notAfter` certifikátu ze serveru.

## Síťová cesta

CC3–CC5 jdou na veřejnou adresu hostu (ven z nodu). Ne na Service uvnitř clusteru.
Lokálně: `CERT_CHECK_RESOLVE="host1=172.18.0.10,host2=172.18.0.11"` nahradí DNS.

## Metriky a alert

Alert dodává Cluster Radar sám. Existující alerty uživatele se nekontrolují.

`GET /metrics` (hodnoty z posledního běhu):
- `clusterradar_cert_not_after_timestamp_seconds{namespace,secret,host}`
- `clusterradar_cert_check_status{host,check}` (0 pass, 1 warn, 2 fail, 3 error, 4 skip)

PrometheusRule (soubor `apps/cert-check/deploy/prometheusrule.yaml`, Jakub ho dá do chartu):
- `ClusterRadarCertExpiring`: méně než 7 dní, `severity: critical`
- `ClusterRadarCertExpiringSoon`: méně než 30 dní, `severity: warning`

## Rozhraní

- CLI: `cert-check run [--namespace X]` → JSON běhu (spec 01) na stdout
- HTTP: `POST /api/v1/run` s tělem `{"namespace": null}`, `GET /healthz`, `GET /metrics`
- RBAC: `get`, `list` na `ingresses`, `gateways`, `httproutes`, `secrets`

## Bezpečnost

- Kód čte jen `data["tls.crt"]`. Nikdy `tls.key`.
- Nelogovat obsah certifikátu ani Secretu.

## Testy (kind)

Certifikáty vytvoří `apps/cert-check/tests/gen-certs.sh` (openssl, vlastní CA).

| ID | Příprava | Očekávání |
|---|---|---|
| T1 | Platný certifikát, 90 dní | Vše `pass` |
| T2 | 20 dní | CC2 `warn` |
| T3 | 5 dní | CC2 `fail` |
| T4 | Vypršel | CC2 `fail` |
| T5 | Host není v SAN | CC2 `fail` |
| T6 | Secret chybí | CC1 `fail`, CC2 a CC4 `skip` |
| T7 | `CERT_CHECK_RESOLVE` ukazuje na server s jiným certifikátem | CC4 `fail` |
| T8 | Host se nepřeloží | CC3 `fail`, CC4 a CC5 `skip` |
| T9 | Backend bez endpointů (503) | CC5 `fail` |

## Mimo rozsah

TLS ukončené mimo cluster (externí load balancer). Ověření řetězce k CA. mTLS. Service typu LoadBalancer.

## Úkoly

- [x] Načtení cílů (Ingress, Gateway, HTTPRoute)
- [x] Kontroly CC1–CC5
- [x] CLI, HTTP API, `/metrics`
- [x] PrometheusRule
- [x] Testy T1–T9 spustitelné jedním příkazem
- [x] Dockerfile, README
- [x] Pole `targets[]` ve výstupu běhu
- [x] CC6 `alert_present`
