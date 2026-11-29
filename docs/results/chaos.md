# Řízená porucha (modul 3, spec 60): výsledky na clusteru

Spuštěno 29. 11. 2026 přes web (https://radar.gphoenix.eu → Řízená porucha), Chaos Mesh 2.8.8 na Talos, testovací
služba `scn-chaos/podinfo`.

| Scénář | Porucha | Očekávaný alert | Alert | Obnova | Výsledek | Odpovídá očekávání |
|---|---|---|---|---|---|---|
| K1 Pád aplikace | PodChaos pod-failure, 3 min | `ClusterRadarChaosTargetDown` | **za 70 s** | služba za 30 s, alert zmizel za 10 s | alerting funguje | ano |
| K4 Přetížené CPU | StressChaos CPU 100 %, 3 min | `ClusterRadarChaosCpuSaturated` (pravidlo neexistuje) | **nepřišel** do 180 s | služba v pořádku | **slepé místo** | ano |
| K2 Výpadek sítě podu | NetworkChaos loss 100 % | `ClusterRadarChaosTargetDown` | neověřeno | | | |
| K3 Pomalá odpověď | NetworkChaos delay 12 s | `ClusterRadarChaosTargetDown` | neověřeno | | | |

Časová osa K1: předkontrola (pravidlo existuje, target up) → porucha +0 s → alert +70 s → konec poruchy +180 s →
služba obnovena +210 s → alert zmizel +220 s. Doba do alertu odpovídá nastavení: scrape interval 30 s, `for: 30s`,
Alertmanager `group_wait`.

K4 ukazuje smysl modulu: na saturaci CPU v clusteru žádné pravidlo není, takže při skutečném výpadku by nikdo nedostal
upozornění. Předkontrola to pozná už před poruchou (`alert_rule_present = fail`), porucha to potvrdí.

Po obou bězích v `scn-chaos` nezůstal žádný objekt Chaos Mesh (úklid funguje).

K2 a K3 (NetworkChaos) zatím neběžely: s Cilium (eBPF) je to největší zbývající riziko modulu.
