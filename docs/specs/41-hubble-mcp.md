# 41 – Hubble MCP server

**Osoba:** Adam (návrh) · **Aplikace:** `apps/hubble-mcp`

**Cíl:** MCP server, přes který agent čte síťové flows z Hubble. Zjistí, jestli provoz Promethea na službu teče a jestli ho něco zahazuje.

## Implementace

- Python, FastMCP, streamable HTTP, port 8080, cesta `/mcp`.
- Image obsahuje `hubble` CLI. Volání: `hubble observe --server $HUBBLE_RELAY -o json ...`
- `HUBBLE_RELAY` výchozí `hubble-relay.kube-system.svc:80`.
- Jen čtení. Žádné jiné hubble příkazy než `observe` a `status`.

## Nástroje

**`hubble_flows`**

| Parametr | Typ | Výchozí |
|---|---|---|
| `src_namespace` | str | povinný |
| `src_pod` | str \| None | None (prefix jména podu) |
| `dst_namespace` | str | povinný |
| `dst_pod` | str \| None | None |
| `dst_port` | int \| None | None |
| `verdict` | `FORWARDED` \| `DROPPED` \| `ERROR` \| None | None (všechny) |
| `since` | str | `5m` |
| `limit` | int | 500 |

Výstup je **agregovaný** (šetří tokeny):

```json
{
  "total_flows": 24,
  "groups": [
    {"src": "monitoring/prometheus-kps-prometheus-0", "dst": "scn-07/podinfo-7d9f", "dst_port": 9898,
     "verdict": "DROPPED", "drop_reason": "POLICY_DENIED", "count": 24, "last_seen": "2026-11-20T10:04:31Z"}
  ]
}
```

**`hubble_drops`** (`namespace`, `since="15m"`): všechny DROPPED flows, kde je `namespace` zdroj nebo cíl. Seskupené podle `src`, `dst`, `dst_port`, `drop_reason`.

## Chyby

Relay nedostupný nebo CLI selže → nástroj vrátí `{"error": "<text>"}`. Ne výjimku.

## Testy

| Scénář | Volání | Očekávání |
|---|---|---|
| S00 | `hubble_flows(monitoring, prometheus, scn-00, dst_port=9898)` | FORWARDED, count > 0 |
| S07 | totéž pro `scn-07` | DROPPED, `POLICY_DENIED` |
| S09 | totéž pro `scn-09` | FORWARDED |
| – | Relay vypnutý | `{"error": ...}` |

## Úkoly

- [ ] Nástroje `hubble_flows`, `hubble_drops`
- [ ] Agregace výstupu
- [ ] Testy (tabulka výše)
- [ ] Dockerfile, README
