# Výsledky měření (spec 31)

| Soubor | Co |
|---|---|
| `smoke-haiku-2026-11-23.csv` | Ruční kontrolní běh na cloud clusteru, Haiku, 1 běh na scénář (S00–S10). Není to měření podle spec 31. Tokeny nejspíš jen za poslední volání modelu. Bez scrape-check (agent bez `lastError`). |
| `measurement.csv` | Měření podle spec 31: sada `test`, Sonnet, 3 běhy (`scenarios/measure.py`). Zatím neproběhlo. |
