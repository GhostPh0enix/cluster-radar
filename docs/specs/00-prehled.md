# 00 – Přehled projektu

**Cíl:** Do 30. 11. 2026 nasadit Cluster Radar (modul 1 a modul 2) přes ArgoCD. Změřit agenta na scénářích poruch.

## Moduly

| Modul | Co dělá | AI |
|---|---|---|
| 1 Kontrola certifikátů | Pro každý TLS host provede 5 kontrol (Secret, platnost, DNS, TLS, HTTP). Řekne, které kontroly neprošly. | Ne |
| 2 Kontrola sběru metrik | Uživatel napíše dotaz: „Ze služby X nechodí metriky. Proč?“ Porovnávač dá vodítka. Agent hledá příčinu krok po kroku. | Ano |
| 3 Řízená porucha | Volitelné, jen pokud zbude čas. Návrh ve spec 60. | – |

Priorita signálů v modulu 2: metriky (nutné) → logy (pokud zbude čas) → alerty (volitelné).

## Specy

| Č. | Spec | Osoba |
|---|---|---|
| 01 | Kontrakt: nález a diagnóza | všichni |
| 02 | Struktura repa a konvence | všichni |
| 10 | Platforma | Jakub |
| 11 | Lokální prostředí kind | Jakub |
| 20 | Kontrola certifikátů | Anna |
| 30 | Porovnávač scrape | Jana |
| 31 | Scénáře poruch a měření | Jana (+ Adam při měření) |
| 40 | Agent | Adam |
| 41 | Hubble MCP server | Adam |
| 50 | Web UI a backend | Jakub |
| 60 | Řízená porucha a ověření alertu (NÁVRH, volitelné) | **NEPŘIŘAZENO** |

## Etapy

| Etapa | Termín | Hotovo, když |
|---|---|---|
| E0a Lokální prostředí | 18. 11. | `hack/kind/up.sh` běží u všech (spec 11) |
| E1 Kontrakty | 18. 11. | Specy 01 a 02 jsou v `main` |
| E2 Vývoj lokálně | 23. 11. | Každá aplikace běží na kind. Testy ze spec prochází. |
| E0b Cloud cluster | 23. 11. | Spec 10 je hotový |
| E3 Integrace | 26. 11. | Vše je nasazené přes ArgoCD. End-to-end běh funguje. |
| E4 Měření | 28. 11. | Výsledky podle spec 31 jsou v `docs/results/` |
| Rezerva, prezentace | 30. 11. | – |

## Co dělat bez hotové platformy

| Osoba | Lokálně na kind | Potřebuje cloud cluster |
|---|---|---|
| Anna | Celý modul 1. Certifikáty ze skriptu. `CERT_CHECK_RESOLVE` místo veřejné DNS. | Jen závěrečný test na veřejné doméně |
| Jana | Celý porovnávač. Scénáře S00–S10. | Ne |
| Adam | Kagent, agent, Hubble MCP. Potřebuje Cilium a Hubble v kind. | Ne |

Podmínka: spec 11 je hotový. Do té doby: studium, prototyp proti libovolnému kind clusteru.

## Obecná pravidla

1. Spec je zdroj pravdy. Změna chování = nejdřív MR do spec.
2. Jeden spec = jeden GitLab issue. Sekce „Úkoly“ = checklist v issue.
3. Práce ve větvi `<číslo-issue>-<popis>`. Merge do `main` jen přes MR. Merguje Jakub.
4. Do clusteru nasazuje jen ArgoCD. Ostatní mají v cloud clusteru jen čtecí přístup.
5. Žádné tajné údaje v Gitu (API klíče, hesla, kubeconfig).
6. Nikdy nečti `tls.key`. Obsah Secretů nikdy neposílej do LLM.
7. Agent a jeho nástroje v clusteru nic nemění.
8. Každá aplikace se spustí lokálně na kind podle svého README.
9. Něco tě blokuje? Napiš to do issue hned.
10. AI nástroje na psaní kódu jsou povolené. Za kód odpovídá autor.
