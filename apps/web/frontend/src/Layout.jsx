import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Activity, ChevronRight, Flame, FlaskConical, Home, Moon, ScanSearch, Settings, ShieldCheck, Sparkles, Sun } from "lucide-react";
import { useState } from "react";

import { useApi } from "./api.js";

// Navigace: sekce jako v designu (Přehled / Moduly), nastavení dole.
const NAV = [
  { section: "Přehled", items: [{ to: "/", label: "Domů", icon: Home, end: true }] },
  {
    section: "Moduly",
    items: [
      { to: "/moduly/certifikaty", label: "Certifikáty", icon: ShieldCheck, badge: "cert" },
      { to: "/moduly/sber-metrik", label: "Sběr metrik", icon: ScanSearch },
      { to: "/moduly/diagnostika-metrik", label: "Diagnostika (AI agent)", icon: Activity, badge: "agent" },
      { to: "/moduly/rizena-porucha", label: "Řízená porucha", icon: Flame },
    ],
  },
  { section: "Testování", items: [{ to: "/scenare", label: "Testovací scénáře", icon: FlaskConical }] },
];

const CRUMBS = {
  "/": [],
  "/moduly/certifikaty": ["Moduly", "Certifikáty"],
  "/moduly/sber-metrik": ["Moduly", "Kontrola sběru metrik"],
  "/moduly/diagnostika-metrik": ["Moduly", "Diagnostika metrik"],
  "/moduly/rizena-porucha": ["Moduly", "Řízená porucha"],
  "/scenare": ["Testování", "Testovací scénáře"],
  "/nastaveni": ["Nastavení"],
};

function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "dark");
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("radar-theme", next); } catch { /* bez úložiště jen pro tuto stránku */ }
    setTheme(next);
  };
  return [theme, toggle];
}

export default function Layout() {
  const location = useLocation();
  const navigate = useNavigate();
  const [theme, toggleTheme] = useTheme();
  const { data: overview } = useApi("/overview", 15000);
  const { data: status } = useApi("/status", 30000);

  const badges = {
    cert: overview?.cert_check?.targets_fail
      ? { n: overview.cert_check.targets_fail, cls: "fail" }
      : overview?.cert_check?.targets_warn
        ? { n: overview.cert_check.targets_warn, cls: "warn" }
        : null,
    agent: overview?.investigations?.running ? { n: overview.investigations.running, cls: "brand" } : null,
  };
  const crumbs = CRUMBS[location.pathname] || [];
  const online = status && status.cert_check && status.agent;

  return (
    <div className="app">
      <aside className="sidebar">
        <Link to="/" className="brand">
          <img src="/logo.svg" alt="" />
          <div>
            <div className="brand-name">Cluster <span>Radar</span></div>
            <div className="brand-sub">Diagnostika Kubernetes clusteru</div>
          </div>
        </Link>

        <div className="sidebar-cta">
          <button className="btn btn-primary btn-block" onClick={() => navigate("/moduly/diagnostika-metrik")}>
            <Sparkles /> Zeptat se agenta
          </button>
        </div>

        <nav className="nav">
          {NAV.map((group) => (
            <div className="nav-section" key={group.section}>
              <div className="nav-label">{group.section}</div>
              {group.items.map((item) => {
                const Icon = item.icon;
                const badge = item.badge && badges[item.badge];
                return (
                  <NavLink key={item.to} to={item.to} end={item.end} className="nav-item">
                    <Icon /> {item.label}
                    {badge ? <span className={`badge ${badge.cls}`}>{badge.n}</span> : null}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="cluster-card">
            <div className="row">
              <b>Cluster brno1</b>
              <span className={`dot ${status ? (online ? "ok" : "warn") : ""}`} />
            </div>
            <small>
              {status?.demo ? "Ukázková data (demo)" : status ? (online ? "Moduly dostupné" : "Některý modul nedostupný") : "Zjišťuji stav…"}
            </small>
          </div>
          <NavLink to="/nastaveni" className="nav-item">
            <Settings /> Nastavení
          </NavLink>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <nav className="crumbs" aria-label="Drobečková navigace">
            <Link to="/" className={crumbs.length ? "" : "current"} style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
              <Home /> Domů
            </Link>
            {crumbs.map((c, i) => (
              <span key={c} style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                <ChevronRight className="sep" />
                <span className={i === crumbs.length - 1 ? "current" : ""}>{c}</span>
              </span>
            ))}
          </nav>
          <div className="topbar-right">
            {overview?.demo ? <span className="pill violet">Demo data</span> : null}
            <button className="icon-btn" onClick={toggleTheme} title={theme === "dark" ? "Světlý motiv" : "Tmavý motiv"}>
              {theme === "dark" ? <Sun /> : <Moon />}
            </button>
            <Link className="icon-btn" to="/nastaveni" title="Nastavení">
              <Settings />
            </Link>
          </div>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
