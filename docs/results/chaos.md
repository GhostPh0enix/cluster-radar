# Řízená porucha (modul 3, spec 60): výsledky na clusteru

Spuštěno 29. 11. 2026 (K2 jako NetworkPolicy po opravě runneru) přes web (https://radar.gphoenix.eu → Řízená porucha), Chaos Mesh 2.8.8 na Talos, testovací
služba `scn-chaos/podinfo`.

| Scénář | Porucha | Očekávaný alert | Alert | Obnova | Výsledek | Odpovídá očekávání |
|---|---|---|---|---|---|---|
| K1 Pád aplikace | PodChaos pod-failure, 3 min | `ClusterRadarChaosTargetDown` | **za 70 s** | služba za 30 s, alert zmizel za 10 s | alerting funguje | ano |
| K2 Síťová politika odřízne Prometheus | NetworkPolicy bez namespace monitoring, 3 min | `ClusterRadarChaosTargetDown` | **za 80 s** | služba za 10 s, alert zmizel za 10 s | alerting funguje | ano |
| K4 Přetížené CPU | StressChaos CPU 100 %, 3 min | `ClusterRadarChaosCpuSaturated` (pravidlo neexistuje) | **nepřišel** do 180 s | služba v pořádku | **slepé místo** | ano |
| K2 (původní) Výpadek sítě | NetworkChaos loss 100 % | `ClusterRadarChaosTargetDown` | – | – | **porucha se neprojevila** | – |
| K3 (původní) Pomalá odpověď | NetworkChaos delay 12 s | `ClusterRadarChaosTargetDown` | – | – | **porucha se neprojevila** | – |

Časová osa K1: předkontrola (pravidlo existuje, target up) → porucha +0 s → alert +70 s → konec poruchy +180 s →
služba obnovena +210 s → alert zmizel +220 s. Doba do alertu odpovídá nastavení: scrape interval 30 s, `for: 30s`,
Alertmanager `group_wait`.

K4 ukazuje smysl modulu: na saturaci CPU v clusteru žádné pravidlo není, takže při skutečném výpadku by nikdo nedostal
upozornění. Předkontrola to pozná už před poruchou (`alert_rule_present = fail`), porucha to potvrdí.

Po obou bězích v `scn-chaos` nezůstal žádný objekt Chaos Mesh (úklid funguje).

## NetworkChaos na Talosu nefunguje

Původní K2 a K3 (NetworkChaos) se do podu nedostaly: Chaos Mesh hlásí `unable to set ip tables chains for pod`.
Chaos Mesh nastavuje síťové poruchy přes legacy iptables, Talos má jen nftables. Runner tehdy chybu nepoznal,
chybějící alert vyhodnotil jako slepé místo a oba objekty zůstaly viset na finalizeru. Opraveno:

- runner do 60 s ověří, že porucha působí (`AllInjected`), jinak běh skončí chybou a nevyhodnocuje se,
- neprojevenou poruchu po smazání uvolní (odebere finalizer), projevenou nikdy,
- K2 je teď NetworkPolicy, která odřízne namespace `monitoring` (vynucuje Cilium), K3 je vypuštěný.

Pro prezentaci: i tohle je výsledek. Nástroj pro chaos engineering nemusí v daném clusteru umět všechno a runner
musí rozlišit „alert nepřišel“ od „porucha se vůbec nestala“.

## Demo prostředí a výpadek nodu (spec 61, 12. 12. 2026)

Testy D1–D3 na e-shopu Pražírna (namespace `shop`, `orders`), alert `PrazirnaServiceDown` s filtrem na službu.
Spuštěno přes chaos-check API v clusteru, jeden běh po druhém.

| Test | Porucha | Čekaný alert | Alert | Obnova | Výsledek | Odpovídá očekávání |
|---|---|---|---|---|---|---|
| D1 Výpadek storefront | PodChaos pod-failure `shop/storefront`, 2 min | `PrazirnaServiceDown` (shop, storefront) | **za 40 s** | ihned po konci, alert zmizel za 40 s | alerting funguje | ano |
| D2 Výpadek workeru se službami orders | NodeFailure `auto` → `kube-worker-1` (cordon + pod-failure všech podů povolených namespace na nodu), 3 min | `PrazirnaServiceDown` (orders) | **za 50 s** | node uncordon +192 s, služby ihned, alert zmizel za 50 s | alerting funguje | ano |
| D3 Přetížené CPU orders-api | StressChaos CPU 100 %, 3 min | `PrazirnaCpuSaturated` (pravidlo neexistuje) | **nepřišel** do 180 s | služba v pořádku | **slepé místo** | ano |

D2: obě služby mají 2 repliky (po jedné na `kube-worker-1` a `kube-worker-5`), `auto` vybral `kube-worker-1`. Alert přišel
přes `up == 0` po podu, i když druhá replika běžela. Po všech třech bězích jsou všechny workery schedulable a žádný nemá
anotaci `cluster-radar/cordoned-by`.
