# Výsledky měření (spec 31)

| Soubor | Co |
|---|---|
| `smoke-haiku-2026-11-23.csv` | Ruční kontrolní běh na cloud clusteru, Haiku, 1 běh na scénář (S00–S10). Není to měření podle spec 31. Tokeny jen za poslední volání modelu (starší verze skriptu). Bez scrape-check (agent bez `lastError`). |
| `measure-test-haiku-2026-11-24.csv` | Ověření `measure.py` na S07 a S10, Haiku, 1 běh. |
| `chaos.md` | Řízená porucha (modul 3): K1 alert za 70 s, K4 slepé místo (alert nepřišel). |
| `baseline.csv` | Srovnání bez agenta: scrape-check + pravidla „první fail → příčina“ na sadě test (fixtures). 3/4, S08 (Kyverno) vyhodnoceno jako timeout. |
| `dev-sonnet-2026-11-29.csv` | DoD spec 40: sada dev, Sonnet 5.5 se scrape-check, 1 běh. **7/7**, 0 falešných nálezů, 15,9 s, 0,064 USD na běh. |
| `measurement-with-scrape-check.csv` | Sada test 3×, Sonnet 5.5 se zapojeným scrape-check: **12/12**, 0 falešných nálezů, 14,7 s (dříve 21 s), 0,064 USD (dříve 0,095). |
| `measurement.csv` | Měření podle spec 31 (24. 11. 2026): sada `test`, `claude-sonnet-5-5`, 3 běhy, ceny 2 / 10 USD za 1M tokenů. |

## Měření spec 31 (24. 11. 2026, Sonnet 5.5, sada test, 3 běhy)

| Metrika | Hodnota |
|---|---|
| Správné `root_cause` | 12 / 12 |
| Falešné nálezy (špatná příčina s `confidence: high`) | 0 |
| Průměrný čas | 21,1 s (S08 nejdéle, 31–36 s) |
| Průměrně volání nástrojů | 8,2 |
| Průměrná cena běhu | 0,095 USD (celkem 1,14 USD) |

Cena je odhad z tokenů (součet přes všechna volání modelu, bez slevy za prompt caching). Agent bez scrape-check.
