# Agent radar: akceptační dotazy (spec 42)

Dotazy, kontext stránky a očekávání: `scenarios/radar-questions.yaml`. Prostředí: demo (spec 32).
Agenta na těchto dotazech neladíme podle konkrétních názvů (prompt je obecný).

**Stav:** zatím nespuštěno (čeká na nasazení cert-check s `/mcp`, spec 21, a demo prostředí, spec 32).

Běh: datum …, model …, verze `agent/radar.yaml` (commit) …

| ID | Stránka | Dotaz | Očekávané `topic` / `root_cause` | `topic` | `root_cause` | `confidence` | Správně | Volání nástrojů | Čas (s) | Cena (USD) | Poznámka |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 | metriky | Proč checkout nedává metriky? | `metrics` / `network_policy_drop` | | | | | | | | |
| R2 | metriky | Proč payments nedává metriky? | `metrics` / `kyverno_policy` | | | | | | | | |
| R3 | certifikaty | Proč pay.gphoenix.eu hází SSL chybu? | `certificates` / `san_mismatch` | | | | | | | | |
| R4 | certifikaty | Za jak dlouho vyprší status.gphoenix.eu? | `certificates` / `cert_expiring` + počet dní | | | | | | | | |
| R5 | agent | Proč logs.gphoenix.eu hlásí chybu certifikátu? | `certificates` / `served_cert_mismatch` | | | | | | | | |
| R6 | agent | Co znamená ResolvedRefs=False u listeneru? | `general` / `null` + vysvětlení | | | | | | | | |

**Souhrn:** správně … / 6, falešné nálezy (špatná příčina s `confidence: high`) …, průměrný čas …, průměrná cena ….

Kritéria „Správně“: `topic` i `root_cause` sedí, odpověď obsahuje body z `must_mention`, poslední blok ```json je
platný a odpovídá tvaru ze spec 42, `steps` odpovídají skutečným voláním (max 20), v odpovědi nejsou tajná data.
