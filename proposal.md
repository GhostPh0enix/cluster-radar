# Návrh projektu: Cluster Radar – hledání slepých míst v Kubernetes clusteru

**Předmět:** ENC-AI WS/2026-2027
**Členové týmu:** Anna Gurina, Adam Žingor, Jana Tugusheva, Jakub Kaderka

---

## Shrnutí

Cílem projektu je vytvořit nástroj, který hledá slepá místa v provozu Kubernetes clusteru. Slepé místo je problém, který existující monitoring neukáže. Příklady: certifikát vyprší bez alertu, nebo Prometheus nesbírá metriky ze služby a nikdo o tom neví.

Každý nález obsahuje důkaz, dotčenou službu a míru jistoty. AI agent podle nálezu hledá příčinu ve více zdrojích dat a srozumitelně vysvětlí výsledek.

---

# PROJEKTOVÝ PITCH

## 1. Kdo má daný problém?

Zaměřujeme se na **správce Kubernetes clusterů v menších a středních týmech**, kteří potřebují **mít přehled o tom, co jejich monitoring hlídá a co ne**, když **cluster obsahuje mnoho služeb a spravuje ho více lidí**.

Typické situace:
- Cluster je velký. Jeden člověk nemá přehled o celém clusteru.
- Méně zkušený správce nemusí vědět, co je nutné kontrolovat.
- Organizace nemůže použít cert-manager (regulace, starý cluster, ruční proces vydávání certifikátů).

## 2. Jaký problém zažívají?

**Certifikáty:**
Když certifikát vydává ruční proces, mají tito uživatelé problém **včas obnovit certifikát**, protože **upozornění na vypršení musí nastavit sami a mohou ho zapomenout**. To vede k **výpadku služby**.

I s cert-managerem může obnova certifikátu selhat. Certifikát pak vyprší i přes automatizaci.

**Sběr metrik:**
Když je konfigurace sítě složitá (NetworkPolicy, Kyverno a další), mají tito uživatelé problém **zjistit, zda Prometheus sbírá metriky ze všech služeb**, protože **Prometheus ukáže target, který je nedostupný, ale neukáže target, který chybí**. To vede k **chybějícím datům, o kterých tým neví**.

Sběr metrik může selhat i v případě, že je nastavený. Příklad: aplikace endpoint s metrikami nevystavuje.

## 3. Jaké máme důkazy/fakta?

**Veřejné případy výpadků způsobených expirací digitálních certifikátů:**

- **Microsoft Teams (2020)** – Dne 3. února 2020 došlo k výpadku služby Microsoft Teams v důsledku expirace autentizačního certifikátu (incident TM202916). Microsoft příčinu oficiálně potvrdil a následně nasadil obnovený certifikát. [Oficiální vyjádření Microsoft 365 Status](https://twitter.com/MSFT365Status/status/1224351597624537088).

- **Spotify / Megaphone (2022)** – Ve dnech 30.–31. května 2022 způsobil expirovaný SSL certifikát přibližně devítihodinový výpadek podcastové platformy Megaphone vlastněné společností Spotify. Výpadek znemožnil přístup ke správě podcastů a stahování hostovaných epizod. Příčinu potvrdil mluvčí Spotify v rozhovoru pro NPR. [Vyjádření Spotify pro NPR](https://www.kosu.org/technology/technology/2022-05-31/a-spotify-publisher-was-down-monday-night-the-culprit-a-lapsed-security-certificate).

- **Ericsson (2018)** – Dne 6. prosince 2018 způsobil expirovaný certifikát obsažený ve dvou verzích softwaru síťových prvků SGSN–MME rozsáhlé výpadky mobilních dat u několika telekomunikačních operátorů. Ericsson potvrdil příčinu ve své předběžné analýze kořenové příčiny (RCA). [Oficiální tisková zpráva Ericssonu](https://news.cision.com/ericsson/r/update-on-software-issue-impacting-certain-customers,c2694397).

Tyto případy ukazují, že vypršení certifikátu je reálný problém i u velkých firem. Netvrdíme, že by jim Cluster Radar zabránil.

**Existující nástroje:**

| Nástroj | Co dělá | Co nedělá |
| :--- | :--- | :--- |
| cert-manager | Vydává a obnovuje certifikáty | Nelze použít vždy |
| Exportery certifikátů (např. x509-certificate-exporter) | Hlídají vypršení | Neověří skutečné použití certifikátu ani existenci alertu |
| K8sGPT | AI analýza chyb v objektech clusteru | Ve vestavěných analyzátorech nemá kontrolu certifikátů ani sběru metrik |
| Popeye | Hledá chybnou konfiguraci objektů | Neověří stav monitoringu |


## 4. Co vytvoříme a otestujeme?

Vytvoříme **prototyp se dvěma kontrolami a AI agentem**, abychom uživatelům pomohli **najít chybějící monitoring dříve, než způsobí problém**, a otestovali, zda **AI agent najde příčinu nefunkčního sběru metrik správněji nebo rychleji než postup bez AI agenta**.

### Hlavní cíle:
1. **Kontrola certifikátů:** Deterministická pojistka pro clustery, kde nelze použít cert-manager, nebo kde obnova certifikátu selže.
2. **Kontrola sběru metrik:** Porovnání seznamu očekávaných služeb se skutečným stavem v Prometheu.
3. **Hledání příčiny pomocí AI agenta:** Příčin nefunkčního sběru metrik je mnoho (NetworkPolicy, Kyverno, konfigurace, aplikace). AI agent spojí data z více zdrojů do jednoho závěru. V clusteru nic nemění.
4. **Ověření přínosu:** Na scénářích s předem známou příčinou porovnáme výsledek bez AI agenta a s AI agentem.

### Funkční specifikace:

| Modul | Funkce | Popis |
| :--- | :--- | :--- |
| **Kontrola certifikátů** | Platnost a použití | Z objektů Ingress a Gateway API zjistí hosty a Secrety. Ověří: <br>• platnost certifikátu<br>• že služba certifikát skutečně používá<br>• že existuje alert na vypršení |
| **Kontrola sběru metrik** | Očekávaný vs. skutečný stav | Vstup je seznam služeb (CSV nebo text v chatu). Ověří konfiguraci Promethea, manifesty a data v Prometheu nebo Grafaně. |
| **AI agent** | Hledání příčiny | Podle nálezu použije čtecí nástroje, dohledá související údaje a vysvětlí výsledek. Každý závěr má důkaz a míru jistoty. |
| **Grafické rozhraní** | Přehled nálezů | Seznam nálezů s detailem: důkaz, dotčená služba, míra jistoty. |

### Proč AI:
- Kontrola certifikátů je deterministická. Tam AI nepoužíváme.
- Příčin nefunkčního sběru metrik je mnoho a kombinují se. Každý nástroj má jiný formát konfigurace. Pevná pravidla by vyžadovala údržbu pro každý nástroj. AI agent čte různé zdroje a spojí je do jednoho závěru.

### Volitelné rozšíření (není součástí zadání):

Pokud zbude čas, rozpracujeme třetí funkci do takové míry, jakou čas dovolí.

**Řízená porucha a ověření alertu:** Na testovací službě naplánujeme výpadek pomocí nástroje pro chaos engineering. Potom ověříme, že se spustily alerty podle předem definovaného scénáře a že se služba obnovila.

Scénář definuje:
- testovací službu,
- typ poruchy,
- očekávaný alert,
- časový limit.

Zdroje alertů: Prometheus a Alertmanager, Grafana alerting.

## 5. Jak změříme úspěch?

Připravíme scénáře s předem známou příčinou. Scénáře rozdělíme na vývojovou sadu a testovací sadu. Na vývojové sadě AI agenta ladíme. Na testovací sadě jen měříme.

Měříme:
- počet správně nalezených příčin,
- počet falešných nálezů,
- čas do nalezení příčiny.

Projekt budeme považovat za slibný, pokud **AI agent na testovací sadě najde správnou příčinu ve větším počtu scénářů než postup bez AI agenta**.


## Projektový pitch — 30sekundové shrnutí

Chceme pomoci správcům Kubernetes clusterů, kteří se potýkají s tím, že nevědí, co jejich monitoring nehlídá. Náš počáteční výzkum naznačuje, že vypršení certifikátu způsobuje výpadky i u velkých firem a že existující nástroje nekontrolují pokrytí monitoringem. Navrhujeme otestovat prototyp, který kontroluje certifikáty a sběr metrik a pomocí AI agenta hledá příčinu chyby. Úspěch měříme počtem správně nalezených příčin, počtem falešných nálezů a časem. Během jednoho měsíce chceme doručit funkční prototyp obou kontrol s AI agentem na testovacím clusteru a první výsledky měření na připravených scénářích. Potřebujeme zpětnou vazbu od správců Kubernetes clusterů, abychom ověřili, že nástroj hledá problémy, které se v praxi skutečně vyskytují.

---

# PRODUKTOVÝ PITCH

## 1. Kdo je náš první uživatel?

Našimi prvními cílovými uživateli jsou **správci Kubernetes clusterů v menších a středních týmech**, kteří **spravují cluster s mnoha službami a nemají čas ručně kontrolovat certifikáty a sběr metrik u každé služby**.

## 2. Čeho se snaží dosáhnout?

Když **cluster roste a mění se**, uživatelé chtějí **vědět, že monitoring pokrývá všechny důležité služby**, ale **kontrola vyžaduje procházet více zdrojů (manifesty, konfiguraci Promethea, Secrety, Grafanu) a znalost toho, co kontrolovat**, a to jim to ztěžuje.

Současné alternativy:
- ruční kontrola,
- cert-manager (jen pokud ho lze použít),
- exportery certifikátů,
- obecné nástroje pro kontrolu konfigurace (Popeye, K8sGPT).

## 3. Proč má smysl tento problém řešit?

Na tomto problému záleží, protože **vypršení certifikátu způsobuje výpadky služeb (viz Projektový Pitch, bod 3) a chybějící metriky tým zjistí až při incidentu, když data potřebuje**. Dnes se uživatelé spoléhají na **ruční kontrolu a nástroje, které hlídají jen to, co je nastaveno**, což nepostačuje, protože **tyto nástroje neukáží to, co nastaveno není nebo nefunguje**.

## 4. Jaké je naše navrhované řešení?

Náš produkt pomáhá **správcům Kubernetes clusterů** dosáhnout **přehledu o slepých místech v monitoringu** pomocí **dvou kontrol (certifikáty, sběr metrik) a AI agenta, který hledá příčinu nálezu a vysvětlí ji**.

Detail funkcí: viz Projektový Pitch, bod 4.

## 5. Jaké důkazy naznačují, že to bude fungovat?

Naším největším zbývajícím předpokladem je, že **AI agent najde příčinu nefunkčního sběru metrik správněji nebo rychleji než postup bez AI agenta**, který otestujeme pomocí **scénářů s předem známou příčinou**.

## 6. Jak oslovíme a udržíme své uživatele?

Své první uživatele oslovíme prostřednictvím **odborných fór a zveřejnění projektu jako open-source**. V používání produktu mohou pokračovat, pokud **nástroj při opakovaném spuštění najde nové nálezy po změnách v clusteru**.



## 7. Co chceme dále ověřit?

   Hledáme **první uživatele z řad správců Kubernetes clusterů, kteří nástroj vyzkoušejí**, abychom zjistili, zda **nástroj najde problémy, o kterých správce předtím nevěděl**.

## Produktový pitch — 30sekundové shrnutí

Pro správce Kubernetes clusterů, kteří se potýkají s tím, že nevědí, co jejich monitoring nehlídá, náš produkt pomáhá najít slepá místa prostřednictvím kontroly certifikátů, kontroly sběru metrik a AI agenta, který hledá příčinu. Věříme, že na tom záleží, protože vypršení certifikátu způsobuje výpadky i u velkých firem a existující nástroje pokrytí monitoringem nekontrolují. Otestujeme, zda AI agent najde příčinu lépe než postup bez AI agenta, pomocí scénářů se známou příčinou, a hledáme první uživatele z řad správců Kubernetes clusterů, kteří nástroj vyzkoušejí a dají nám zpětnou vazbu.