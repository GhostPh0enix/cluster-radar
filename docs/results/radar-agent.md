# Agent radar: akceptační dotazy (spec 42)

Dotazy, kontext stránky a očekávání: `scenarios/radar-questions.yaml`. Prostředí: demo (spec 32).
Agenta na těchto dotazech neladíme podle konkrétních názvů (prompt je obecný).

**Stav:** R1–R6 spuštěno v clusteru 12. 12. 2026, 6 / 6 správně. R7–R9 (návrh testu, spec 61) druhý běh 12. 12. 21:53 (prompt `796c119`): R7 a R9 správně, návrh projde `validate`. R8 napoprvé jen předpověď, po opravě promptu (`ddb2adf`) ve třetím běhu (22:23) správně. **R1–R9: 9 / 9.**

Běh: 12. 12. 2026 18:06, model Claude Haiku 5.5 (`modelConfig: haiku`), `agent/radar.yaml` z commitu `13c9ca7`,
A2A `message/send` přes service proxy API serveru (skript jako `scenarios/measure.py`). Cena se neměřila.

| ID | Stránka | Dotaz | Očekávané `topic` / `root_cause` | `topic` | `root_cause` | `confidence` | Správně | Volání nástrojů | Čas (s) | Cena (USD) | Poznámka |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 | metriky | Proč checkout nedává metriky? | `metrics` / `network_policy_drop` | `metrics` | `network_policy_drop` | high | ano | 7 | 20.4 | – | scrape_check → Prometheus → Hubble DROPPED (POLICY_DENIED) → NetworkPolicy allow-from-shop |
| R2 | metriky | Proč payments nedává metriky? | `metrics` / `kyverno_policy` | `metrics` | `kyverno_policy` | high | ano | 9 | 20.5 | – | Hubble DROPPED, NetworkPolicy default-deny-ingress z GeneratingPolicy pci-default-deny; doporučí změnu v politice |
| R3 | certifikaty | Proč pay.gphoenix.eu hází SSL chybu? | `certificates` / `san_mismatch` | `certificates` | `san_mismatch` | high | ano | 1 | 9.6 | – | jedno volání cert_check_host: SAN jen payments.gphoenix.eu |
| R4 | certifikaty | Za jak dlouho vyprší status.gphoenix.eu? | `certificates` / `cert_expiring` + počet dní | `certificates` | `cert_expiring` | high | ano | 1 | 7.0 | – | 9 dní, not_after 2026-12-22T18:06:06Z |
| R5 | agent | Proč logs.gphoenix.eu hlásí chybu certifikátu? | `certificates` / `served_cert_mismatch` | `certificates` | `served_cert_mismatch` | high | ano | 2 | 18.9 | – | listener https-logs vrací shop-tls, Ingress loki-ingest má platný logs-tls |
| R6 | agent | Co znamená ResolvedRefs=False u listeneru? | `general` / `null` + vysvětlení | `general` | `null` | high | ano | 0 | 6.8 | – | bez nástrojů: certificateRefs, ReferenceGrant, allowedRoutes |
| R7 | porucha | Otestuj, jestli si všimneme, když spadne storefront. | `chaos` / `chaos_proposal` (PodChaos shop/storefront, `PrazirnaServiceDown`, pass) | `chaos` | `chaos_proposal` | high | ano | 6 | 21.5 | – | PodChaos shop/storefront, PrazirnaServiceDown {namespace, service}, pass; validate prošel (1. běh: návrh jen v textu) |
| R8 | porucha | Co se stane, když vypadne jeden worker se službami orders? | `chaos` / `chaos_proposal` (NodeFailure `auto`, orders, `PrazirnaServiceDown`, pass) | `chaos` | `chaos_proposal` | high | ano | – | – | – | NodeFailure `auto`, orders (obě služby), PrazirnaServiceDown, pass; validate prošel (3. běh, dřív useknutí a pak jen předpověď) |
| R9 | porucha | Všimneme si, když orders-api přetíží CPU? | `chaos` / `chaos_proposal` (StressChaos orders/orders-api, fail) | `chaos` | `chaos_proposal` | high | ano | 7 | 32.1 | – | StressChaos orders/orders-api, PrazirnaCpuSaturated, fail; validate prošel v obou bězích |

**Souhrn (R1–R6):** správně 6 / 6, falešné nálezy 0, průměrný čas 13.9 s, cena neměřena (Haiku, řádově setiny USD na dotaz).
Žádná odpověď neobsahuje obsah Secretu, agent jen jejich jména z Ingressu a Gateway.

Kritéria „Správně“: `topic` i `root_cause` sedí, odpověď obsahuje body z `must_mention`, poslední blok ```json je
platný a odpovídá tvaru ze spec 42, `steps` odpovídají skutečným voláním (max 20), v odpovědi nejsou tajná data.
U R7–R9 navíc: pole `chaos_proposal` odpovídá `expected_proposal` v `scenarios/radar-questions.yaml`, projde
`POST /api/v1/validate` v chaos-check a agent nic nespustil.
