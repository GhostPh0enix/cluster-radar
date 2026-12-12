# 21 – Nástroje cert-check pro agenta a web

**Osoba:** Anna · **Aplikace:** `apps/cert-check` (rozšíření spec 20)

**Cíl:** Agent `radar` (spec 42) a web (spec 51) umí zkontrolovat libovolnou doménu a zjistit, které hosty v clusteru
existují. Kontroly jsou stejné deterministické funkce jako CC1–CC6. Agent nikdy nedostane obsah Secretu.

## HTTP (port 8080, vedle stávajícího `POST /api/v1/run`)

- `GET /api/v1/targets` → `{"targets": [{"kind", "namespace", "name", "host"}]}`: hosty z Ingress a Gateway (discovery).
- `POST /api/v1/check-host` `{"host": "shop.example.cz", "port": 443}` → JSON běhu (spec 01) pro jeden host:
  - host je mezi cíli v clusteru → všechny kontroly CC1–CC6 pro tento cíl (u více cílů se stejným hostem všechny),
  - host není v clusteru → jen síťové kontroly: `dns_resolve`, `tls_match` jako „server vrací platný certifikát pro host“
    (bez porovnání se Secretem), `secret_validity` z certifikátu serveru, `http_reachable`. `secret_present` a
    `alert_present` = `skip`.
  - navíc `result.certificate` = certifikát, který server vrátil (viz níže), nebo `null`.
- `POST /api/v1/run` přijme volitelně `{"hosts": [...]}`: jen cíle s těmito hosty.
- Validace: `host` = DNS jméno (RFC 1123, max 253 znaků), `port` 1–65535. Jinak 400.

## Certifikát ve výstupu (jen veřejná data)

```json
{"subject": "CN=shop.gphoenix.eu", "issuer": "CN=R11,O=Let's Encrypt,C=US", "san": ["shop.gphoenix.eu"],
 "not_before": "2026-12-01T00:00:00Z", "not_after": "2027-03-01T00:00:00Z", "days_left": 79,
 "serial": "…", "sha256": "…", "self_signed": false, "source": "server|secret"}
```

Nikdy: PEM, privátní klíč, `data` Secretu, tokeny. Test to hlídá (žádný řetězec `BEGIN` ani `PRIVATE` ve výstupu).

## MCP (`/mcp`, streamable HTTP, FastMCP jako scrape-check)

| Nástroj | Parametry | Vrací |
|---|---|---|
| `cert_list_targets` | – | jako `GET /api/v1/targets` |
| `cert_check_host` | `host: str, port: int = 443` | jako `POST /api/v1/check-host` |
| `cert_check_cluster` | `namespace: str \| None = None` | jako `POST /api/v1/run` (bez `findings[].evidence` delších než 2000 znaků) |

Popisy nástrojů česky nebo anglicky, krátce: co kontroluje a že nevrací tajná data.

## Nasazení

Service `cert-check` port 8080 už existuje. Kagent `RemoteMCPServer` `cert-check` → `http://cert-check.cluster-radar.svc:8080/mcp`
(`agent/mcp-servers.yaml`). RBAC beze změny (Secrety čte jen cert-check sám, kvůli CC1/CC2).

## Hotovo, když

- Testy: check-host pro host v clusteru i mimo něj (fixtures), validace vstupu, žádná tajná data ve výstupu, MCP nástroje.
- `GET /api/v1/targets` a `POST /api/v1/check-host` fungují v clusteru (`shop.gphoenix.eu`, `pay.gphoenix.eu`).
