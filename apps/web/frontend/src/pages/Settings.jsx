import { useEffect, useState } from "react";
import { Check, Info, KeyRound, Link2, Loader2, Moon, Sun } from "lucide-react";

import { api, useApi } from "../api.js";

const MODEL_NOTES = {
  "claude-haiku-5-5": "Rychlý a levný (~0,01 USD na dotaz). Na ladění a běžné dotazy.",
  "claude-sonnet-5-5": "Přesnější na složité případy (~0,10 USD na dotaz). Na měření a demo.",
};

export default function Settings() {
  const { data } = useApi("/settings");
  const [values, setValues] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "dark");

  useEffect(() => { if (data) setValues(data.values); }, [data]);

  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("radar-theme", t); } catch { /* jen pro tuto stránku */ }
    setTheme(t);
  }

  async function save() {
    setSaving(true);
    try {
      const res = await api("/settings", { method: "PUT", body: values });
      setValues(res.values);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } finally {
      setSaving(false);
    }
  }

  if (!values) return <div className="empty"><Loader2 className="spin" /></div>;
  const set = (k, v) => setValues({ ...values, [k]: v });

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Aplikace</div>
          <h1>Nastavení</h1>
          <p className="lead">Model agenta, pravidelné kontroly a vzhled.</p>
        </div>
        <button className="btn btn-primary" onClick={save} disabled={saving}>
          {saving ? <Loader2 className="spin" /> : <Check />} {saved ? "Uloženo" : "Uložit"}
        </button>
      </div>

      <div className="grid-2">
        <div className="stack">
          <div className="card">
            <div className="card-head"><h2>Model agenta</h2></div>
            <div className="card-body stack" style={{ gap: 10 }}>
              {data.models.map((m) => (
                <button
                  type="button"
                  key={m.id}
                  className={`option-card ${values.agent_model === m.id ? "on" : ""}`}
                  onClick={() => set("agent_model", m.id)}
                >
                  <span className="radio" />
                  <span>
                    <b style={{ color: "var(--ink-strong)" }}>{m.name}</b>
                    <div className="muted" style={{ fontSize: 12.5 }}>{MODEL_NOTES[m.id]}</div>
                  </span>
                </button>
              ))}
              <div className="banner info" style={{ margin: 0 }}>
                <Info />
                <span className="grow" style={{ fontSize: 12.5 }}>
                  Zatím jen evidence. Agenta spravuje ArgoCD, skutečný model se mění v Gitu
                  (<code>agent/agent.yaml</code>, <code>modelConfig</code>).
                </span>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h2>Kontrola certifikátů</h2></div>
            <div className="card-body grid-2" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <div className="field">
                <label htmlFor="interval">Interval kontroly</label>
                <select
                  id="interval"
                  className="select"
                  value={values.cert_check_interval_h}
                  onChange={(e) => set("cert_check_interval_h", Number(e.target.value))}
                >
                  <option value={0}>Vypnuto</option>
                  <option value={1}>Každou hodinu</option>
                  <option value={6}>Každých 6 hodin</option>
                  <option value={24}>Jednou denně</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="warn">Varovat před expirací</label>
                <input
                  id="warn"
                  className="input"
                  type="number"
                  min={1}
                  max={365}
                  value={values.expiry_warn_days}
                  onChange={(e) => set("expiry_warn_days", Number(e.target.value))}
                />
                <span className="hint">dní (spec 20: 21)</span>
              </div>
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head"><h2>Vzhled</h2></div>
            <div className="card-body">
              <div className="segmented">
                <button className={theme === "dark" ? "on" : ""} onClick={() => applyTheme("dark")}><Moon size={14} /> Tmavý</button>
                <button className={theme === "light" ? "on" : ""} onClick={() => applyTheme("light")}><Sun size={14} /> Světlý</button>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h2>Připojení</h2><Link2 size={16} className="muted" /></div>
            <div className="card-body stack" style={{ gap: 10 }}>
              <div><div className="muted" style={{ fontSize: 12.5 }}>cert-check</div><code>{data.connections.cert_check_url}</code></div>
              <div><div className="muted" style={{ fontSize: 12.5 }}>Agent (A2A)</div><code style={{ wordBreak: "break-all" }}>{data.connections.a2a_url}</code></div>
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h2>Přihlášení</h2><KeyRound size={16} className="muted" /></div>
            <div className="card-body muted" style={{ fontSize: 13 }}>
              HTTP Basic. Jméno a heslo jsou v Secretu <code>cluster-radar/web-basic-auth</code>.
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
