# Nahrávka hlasů pro ElevenLabs (klon hlasu)

Každá čte svůj text, 30 až 40 s. Text obsahuje slova, která pak ve videu zazní (Cluster Radar, Kubernetes,
certifikát, Secret, metriky, alert), a různou intonaci (otázka, zvolání, klidné vysvětlení), aby klon zněl přirozeně.
Role podle `scenar.md`: uživatel (Petr, s ženským hlasem klidně Petra) a průvodce.

## Hlas 1: uživatelka (správkyně, je ve stresu, pak se jí uleví)

> Dobrý den, starám se o servery našeho e-shopu. Ráno otevřu Grafanu a co nevidím? Služba reviews: žádná data!
> Jak to, že mi nechodí metriky? Kdo tu službu vůbec nastavoval? A do toho volá kolega, že nefungují platby.
> Certifikát je špatně a prohlížeč hlásí chybu. Ajajaj, výpadek! Minulý týden si toho nikdo nevšiml a volali nám
> až zákazníci. Tentokrát to chci vědět dřív. Aha… takže stačí opravit tenhle jeden řádek? To je úleva.
> Díky, to šlo opravdu rychle.

## Hlas 2: průvodkyně (klidně, sebejistě, vysvětluje)

> Představujeme Cluster Radar, asistenta pro správce Kubernetes. Když ze služby přestanou chodit metriky, nebo
> začne padat HTTPS, najde příčinu i s důkazem. Agent sám projde stejné kroky jako zkušený administrátor:
> ServiceMonitor, Prometheus, síťové toky i certifikáty. V clusteru nic nemění, jen čte. Žádný strach, zeptáme se
> tady. Certifikát je vystavený na jiné jméno a víme, který Secret opravit. Výpadek si navíc vyzkoušíte dřív, než
> přijde doopravdy. Stačí jedno kliknutí. Cluster Radar. Příčinu najde za vás.

## Jak nahrávat

- Tichá místnost bez ozvěny (ideálně s nábytkem a závěsy), telefon nebo mikrofon asi 20 cm od úst.
- Jedno souvislé čtení vlastním tempem, jako by šlo o video. Nespěchat, mezi větami krátká pauza.
- Bez hudby a hluku v pozadí, bez úprav a filtrů. Formát WAV nebo MP3 (44,1 kHz).
- Přeřeknutí nevadí, větu stačí zopakovat a chybu pak vystřihnout.
- ElevenLabs (Instant Voice Cloning) zvládne i 30 s, ale s minutou zní klon věrněji. Když bude chvilka, ať každá
  přečte oba texty (asi 70 s). Čeština funguje s modelem Multilingual v2.
- Hlas lze v ElevenLabs klonovat jen se souhlasem dané osoby. Kolegyně ho dávají tím, že nahrávku pořídí samy.
