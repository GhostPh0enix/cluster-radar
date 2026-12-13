import { Link, NavLink, Outlet } from "react-router-dom";
import { Bot, ClipboardCheck, Flame, FlaskConical, LayoutGrid, Moon, ScanSearch, Settings, ShieldCheck, Sun } from "lucide-react";
import { useEffect, useState } from "react";

import { useApi } from "./api.js";

const NAV = [
  {
    items: [
      { to: "/", label: "Přehled", icon: LayoutGrid, end: true },
      { to: "/moduly/certifikaty", label: "Certifikáty", icon: ShieldCheck, badge: "cert" },
      { to: "/moduly/sber-metrik", label: "Metriky", icon: ScanSearch },
      { to: "/moduly/diagnostika-metrik", label: "Agent", icon: Bot, badge: "agent" },
      { to: "/moduly/rizena-porucha", label: "Porucha", icon: Flame },
    ],
  },
  { section: "Testování", items: [{ to: "/scenare", label: "Scénáře", icon: FlaskConical }] },
];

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
  const [theme, toggleTheme] = useTheme();
  const { data: overview, reload: reloadOverview } = useApi("/overview", 15000);
  const { data: status } = useApi("/status", 30000);
  const { data: profile, reload: reloadProfile } = useApi("/profile", 30000);

  // Nastavení po přepnutí dat pošle událost: odznak se změní hned.
  useEffect(() => {
    const onSwitch = () => { reloadProfile(); reloadOverview(); };
    window.addEventListener("radar-profile", onSwitch);
    return () => window.removeEventListener("radar-profile", onSwitch);
  }, [reloadProfile, reloadOverview]);
  const profileLabel = profile && profile.active !== "ukazka"
    ? (profile.profiles.find((p) => p.active)?.label || profile.active).toLowerCase() + " data"
    : null;

  const badges = {
    cert: overview?.cert_check?.targets_fail
      ? { n: overview.cert_check.targets_fail, cls: "fail" }
      : overview?.cert_check?.targets_warn
        ? { n: overview.cert_check.targets_warn, cls: "warn" }
        : null,
    agent: overview?.investigations?.running ? { n: overview.investigations.running, cls: "brand" } : null,
  };
  const down = status ? ["cert_check", "agent", "radar", "scrape_check", "chaos_check"].filter((k) => status[k] === false) : [];
  const clusterTitle = !status ? "Zjišťuji stav…" : down.length ? `Nedostupné: ${down.join(", ")}` : "Všechny moduly dostupné";

  return (
    <div className="app">
      <aside className="sidebar">
        <Link to="/" className="brand">
          <img src="/logo.svg" alt="" />
          <span className="brand-name">Cluster <span>Radar</span></span>
        </Link>

        <nav className="nav">
          {NAV.map((group, gi) => (
            <div className="nav-section" key={gi}>
              {group.section ? <div className="nav-label">{group.section}</div> : null}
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
          <div className="cluster-line" title={clusterTitle}>
            <span className={`dot ${status ? (down.length ? "warn" : "ok") : ""}`} />
            <b>brno1</b>
            {status?.demo ? <span className="faint">demo</span> : null}
            {profileLabel ? <span className="tag data-tag" title="Aktivní data (Nastavení)">{profileLabel}</span> : null}
          </div>
          <NavLink to="/stav" className="nav-item">
            <ClipboardCheck /> Stav projektu
          </NavLink>
          <div className="foot-row">
            <NavLink to="/nastaveni" className="nav-item grow">
              <Settings /> Nastavení
            </NavLink>
            <button className="icon-btn" onClick={toggleTheme} title={theme === "dark" ? "Světlý motiv" : "Tmavý motiv"}>
              {theme === "dark" ? <Sun /> : <Moon />}
            </button>
          </div>
        </div>
      </aside>

      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
