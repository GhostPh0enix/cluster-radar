// Stav projektu (spec 52): přehled na konec videa. Obsah je v datech níže, stačí upravit texty.
import { ArrowRight, Bot, CheckCircle2, Compass, Flame, ScanSearch, ShieldCheck, Users } from "lucide-react";

import { PageHead } from "../ui.jsx";

// ------------------------------------------------------------------ obsah

// Hotovo: moduly a jestli používají agenta (tag), pak výsledky měření.
const DONE = [
  { title: "Certifikáty", icon: ShieldCheck, tag: "deterministicky", items: ["Kontrola CC1–CC6", "Agent na vyžádání v chatu"] },
  { title: "Sběr metrik", icon: ScanSearch, tag: "„Proč?“ → agent", agent: true, items: ["Porovnávač SC1–SC8", "Příčinu najde agent"] },
  {
    title: "Řízená porucha", icon: Flame, tag: "deterministicky",
    items: ["Chaos Mesh + ověření alertu", "Výpadek nodu", "Návrh testu agentem", "Původně volitelný modul, stihli jsme ho"],
  },
  {
    title: "Agentní nadstavba", icon: Bot, tag: "agent", agent: true,
    items: ["Agent radar nad všemi moduly", "„Zeptat se“ na každé stránce", "Návrh testu poruchy"],
  },
];

const RESULTS = [
  { value: "12/12", label: "agent na testovací sadě", note: "bez agenta 3/4" },
  { value: "9/9", label: "akceptačních dotazů radaru" },
  { value: "40 s", label: "alert při pádu (D1)" },
  { value: "50 s", label: "výpadek workeru" },
  { value: "CPU", label: "slepé místo odhaleno" },
];

// Z uživatelského testování: co bylo → co je teď.
const FEEDBACK = [
  { was: "Moc textu na stránkách", now: "Jen výsledek, vysvětlení na kliknutí (i)" },
  { was: "Agent jen jako samostatná stránka, u modulů se nešlo zeptat", now: "„Zeptat se“ na každé stránce, Agent pracuje se všemi moduly" },
  { was: "Testovací namespace scn-NN", now: "Realistické demo prostředí (e-shop)" },
];

// Do budoucna a odložené.
const LAYERS = ["DNS", "Service a endpointy", "NetworkPolicy, Cilium/Hubble", "Gateway/Ingress", "TLS", "aplikace"];
const FUTURE = [
  {
    title: "Agent pro obecný troubleshooting",
    text: "Ne jen „co spadlo“, ale „proč spolu dvě věci nekomunikují“. Projde vrstvy z obou směrů toku:",
    layers: LAYERS,
  },
  { title: "Živý průběh kroků agenta", text: "Streaming odpovědi." },
  { title: "Instalace jedním Helm chartem", text: "Do libovolného clusteru s autodetekcí. Návod: docs/onboarding.md." },
];
const POSTPONED = ["Síťové poruchy NetworkChaos (Talos nemá iptables)", "Skutečné vypnutí VM"];

// ------------------------------------------------------------------ stránka

function Column({ icon: Icon, title, tone, children }) {
  return (
    <div className={`card status-col ${tone || ""}`}>
      <div className="card-head"><h2 className="row-title"><Icon className={`status-col-icon ${tone || ""}`} /> {title}</h2></div>
      <div className="card-body stack" style={{ gap: 14 }}>{children}</div>
    </div>
  );
}

export default function ProjectStatus() {
  return (
    <>
      <PageHead title="Stav projektu" />
      <div className="grid-3 status-cols">
        <Column icon={CheckCircle2} title="Hotovo" tone="pass">
          {DONE.map((m) => {
            const Icon = m.icon;
            return (
              <div className="st-group" key={m.title}>
                <div className="st-title">
                  <Icon /> <b>{m.title}</b>
                  <span className={`tag ${m.agent ? "agent" : ""}`}>{m.tag}</span>
                </div>
                <ul className="st-list">{m.items.map((t) => <li key={t}>{t}</li>)}</ul>
              </div>
            );
          })}
          <div className="st-results">
            {RESULTS.map((r) => (
              <div className="st-result" key={r.label}>
                <b>{r.value}</b>
                <span className="muted">{r.label}{r.note ? <span className="faint"> · {r.note}</span> : null}</span>
              </div>
            ))}
          </div>
        </Column>

        <Column icon={Users} title="Z uživatelského testování" tone="accent">
          {FEEDBACK.map((f) => (
            <div className="st-change" key={f.was}>
              <div className="faint st-was">{f.was}</div>
              <div className="st-now"><ArrowRight /> <span>{f.now}</span></div>
            </div>
          ))}
        </Column>

        <Column icon={Compass} title="Do budoucna" tone="violet">
          {FUTURE.map((f) => (
            <div className="st-group" key={f.title}>
              <div className="st-title"><b>{f.title}</b></div>
              <div className="muted">{f.text}</div>
              {f.layers ? (
                <div className="chips st-layers">{f.layers.map((l) => <span className="tag" key={l}>{l}</span>)}</div>
              ) : null}
            </div>
          ))}
          <div className="st-group">
            <div className="st-title"><b>Odloženo</b></div>
            <ul className="st-list faint">{POSTPONED.map((t) => <li key={t}>{t}</li>)}</ul>
          </div>
        </Column>
      </div>
    </>
  );
}
