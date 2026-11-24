# CLAUDE.md

Pokyny pro Claude Code v tomto repu. Stav projektu a další kroky: `docs/handoff.md`, nasazení: `docs/nasazeni.md`.

## Připojování do MetaCentra / e-INFRA (DŮLEŽITÉ)

Síť MUNI / e-INFRA Brno (147.251.x, 78.128.235.x) má ochranu, která opakované nebo neúspěšné pokusy o spojení
vyhodnotí jako útok a zablokuje zdrojovou IP (stalo se 23.–24. 11. 2026, domácí IP byla odříznutá). Proto:

- **Minimalizuj počet spojení.** Spoj více příkazů do jednoho `ssh` volání. Soubory posílej v tomtéž spojení
  (`tar c dir | ssh host 'tar x -C /tmp/x && ...'`) místo samostatného `scp` + `ssh`.
- **Žádné retry smyčky.** Když spojení (SSH, OpenStack API, HTTPS na ingress) selže, zkus to **nejvýš jednou**
  znovu, a to až po pauze (minuty, ne sekundy). Po druhém selhání přestaň a řekni to uživateli.
- **Nepřipojuj/neodpojuj v rychlém sledu.** Žádné opakované krátké `ssh` v cyklu, žádné polling smyčky přes nové
  spojení. Čekání na stav dělej uvnitř jednoho spojení (např. `kubectl wait`, smyčka na straně serveru).
- **Dlouhé úlohy** spouštěj uvnitř jedné SSH session (nebo `nohup` na serveru) a výsledek vyzvedni jedním spojením.
- **OpenStack CLI**: jen nezbytné dotazy, žádné opakované listování v cyklu.
- Timeout spojení = nejspíš blokace IP nebo výpadek, ne důvod zkoušet dál. Uživatel může být na VPN.
- Na jump serveru nespouštěj `pkill -f ...` uvnitř `ssh '...'` (zabije vlastní session).

Přístup: `ssh -i ~/.ssh/claude_jump debian@78.128.235.70` (kubectl, helm, talosctl, kubeconfig na serveru).

## Další pravidla

- Do clusteru jen přes Git + ArgoCD (selfHeal vrací ruční změny).
- Nikdy nečti `tls.key` ani obsah Secretů, nic tajného do Gitu ani do chatu.
- Agent (Kagent) nesmí v clusteru nic měnit (read-only RBAC).
- Sada scénářů `test` slouží jen k měření, agenta na ní neladíme.
