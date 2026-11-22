# hubble-mcp

MCP server (FastMCP, streamable HTTP) pro čtení síťových flows z Hubble. Spec: `docs/specs/41-hubble-mcp.md`.
Volá jen `hubble observe` (CLI v image). Jen čtení.

- Port `8080`, MCP na `/mcp`, `GET /healthz` (liveness, nevolá relay).
- Nástroje: `hubble_flows`, `hubble_drops`. Chyba (relay nedostupný, CLI selže, timeout, špatný vstup) = `{"error": "..."}`, nikdy výjimka.
- Logy: stdout, 1 řádek = 1 JSON objekt (včetně hlášek FastMCP a uvicornu; `FASTMCP_LOG_ENABLED=false` vypne vlastní rich výstup FastMCP).

## Proměnné prostředí

| Proměnná | Výchozí | Význam |
|---|---|---|
| `HUBBLE_RELAY` | `hubble-relay.kube-system.svc:80` | adresa Hubble Relay (`--server`) |
| `HUBBLE_BIN` | `hubble` | cesta k CLI |
| `HUBBLE_TIMEOUT_S` | `20` | timeout volání CLI (dial timeout = min(5, hodnota)) |
| `PORT` | `8080` | port serveru |

## Nástroje

`hubble_flows(src_namespace, src_pod, dst_namespace, dst_pod=None, dst_port=None, verdict=None, since="5m", limit=500)`
`hubble_drops(namespace, since="15m")`

- `src_pod`/`dst_pod` = prefix jména podu. `verdict`: `FORWARDED`, `DROPPED`, `ERROR`.
- `since`: např. `30s`, `5m`, `1h30m`. `limit`: 1-5000, počet nejnovějších flows, ze kterých se agreguje.
- Neověřeno (až na kindu): `hubble observe --since` bez `--last` přes Relay nemusí vracet víc než 20 flows/node; kryje to `test_counts_not_capped_at_20` (HUBBLE_MCP_IT=1).
- `hubble_drops`: `namespace` je zdroj nebo cíl, max. 5000 nejnovějších flows, skupiny podle src, dst, dst_port, drop_reason.

Příklad výstupu:

```json
{
  "total_flows": 24,
  "groups": [
    {"src": "monitoring/prometheus-kps-prometheus-0", "dst": "scn-07/podinfo-7d9f", "dst_port": 9898,
     "verdict": "DROPPED", "drop_reason": "POLICY_DENIED", "count": 24, "last_seen": "2026-11-20T10:04:31Z"}
  ]
}
```

Endpoint mimo pody: `reserved:world` (podle labelu), jinak IP.

## Lokálně na kind

```bash
hack/kind/up.sh --with-kagent        # Cilium + Hubble
kubectl -n kube-system port-forward svc/hubble-relay 4245:80 &
cd apps/hubble-mcp
HUBBLE_RELAY=localhost:4245 uv run --frozen python -m hubble_mcp    # vyžaduje hubble CLI v PATH
```

Bez CLI lokálně: image (níže) a `docker run --network host -e HUBBLE_RELAY=localhost:4245 hubble-mcp:local`.

## Testy

```bash
cd apps/hubble-mcp && uv run --frozen pytest
```

Unit testy běží bez clusteru (falešný `hubble` spustitelný soubor). Falešný `hubble` je skript se shebangem, proto testy služby
běží jen na Linuxu / ve WSL2 (ve Windows projdou jen `test_validation`, `test_aggregate`, `test_logs`). Integrační testy (S00, S07, S09, relay off) se přeskočí, pokud není
`HUBBLE_MCP_IT=1`, `hubble` v PATH a dostupný relay:

```bash
HUBBLE_MCP_IT=1 HUBBLE_RELAY=localhost:4245 uv run --frozen pytest -m integration
```

Předpoklad: scénáře `scn-00`, `scn-07`, `scn-09` běží a Prometheus (`monitoring/prometheus*`) je scrapuje na portu 9898.

## RBAC

Aplikace **nepotřebuje žádný přístup ke Kubernetes API** (žádné resource ani verby, ServiceAccount bez rolí).
Potřebuje jen síťový přístup na `hubble-relay` (`kube-system`, port 80). Pokud je pro Relay `NetworkPolicy`, povolit egress z `cluster-radar` na `hubble-relay:4245/80`.
Relay s TLS není podporován (adresa se předává beze změny jako `--server`, `tls://` nebylo ověřeno).

## Image

```bash
docker build -t hubble-mcp:local apps/hubble-mcp
docker buildx build --platform linux/amd64,linux/arm64 -t <registry>/hubble-mcp:<git-sha> apps/hubble-mcp
```

Hubble CLI `v1.20.4`, ověřený sha256 (amd64, arm64). Bez BuildKitu (`TARGETARCH` nenastaven) se staví `amd64`. Běží jako non-root (uid 10001). Verzi CLI držet shodnou s Cilium v clusteru.
