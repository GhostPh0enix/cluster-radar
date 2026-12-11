// Sdílené prvky stránek: hlavička, čísla, stavové ikony, výběr běhu z historie.
import { useState } from "react";
import { AlertTriangle, CheckCircle2, Info, Loader2, Minus, XCircle } from "lucide-react";

import { STATUS, fmtTime } from "./format.js";

// Hlavička stránky: nadpis, volitelné vysvětlení za ikonou (i), akce vpravo.
export function PageHead({ title, info, children }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="page-head-wrap">
      <div className="page-head">
        <div className="page-title">
          <h1>{title}</h1>
          {info ? (
            <button className={`info-btn ${open ? "on" : ""}`} onClick={() => setOpen(!open)} title="Co to dělá" aria-expanded={open}>
              <Info />
            </button>
          ) : null}
        </div>
        {children ? <div className="page-actions">{children}</div> : null}
      </div>
      {open ? <div className="info-box">{info}</div> : null}
    </div>
  );
}

// Číslo s popiskem. Barvu dostane jen nenulová špatná hodnota.
export function Kpi({ label, value, tone }) {
  const cls = tone && Number(value) > 0 ? tone : "";
  return (
    <div className={`kpi ${cls}`}>
      <div className="kpi-value">{value}</div>
      <div className="kpi-label">{label}</div>
    </div>
  );
}

const ICON = { pass: CheckCircle2, ok: CheckCircle2, warn: AlertTriangle, fail: XCircle, error: XCircle, skip: Minus, running: Loader2 };

export function StatusIcon({ status, title }) {
  const Icon = ICON[status] || Minus;
  return (
    <span className={`check-icon ${status || "skip"}`} title={title || STATUS[status] || "–"}>
      <Icon className={status === "running" ? "spin" : ""} />
    </span>
  );
}

// Výběr běhu z historie jako rozbalovací seznam (šetří místo oproti bočnímu panelu).
export function RunPicker({ runs, selectedId, onSelect, describe }) {
  if (!runs?.length) return null;
  return (
    <select className="select picker" value={selectedId || ""} onChange={(e) => onSelect(runs.find((r) => String(r.id) === e.target.value)?.id)} title="Historie">
      {runs.map((r) => (
        <option key={r.id} value={r.id} disabled={r.status === "running"}>
          {fmtTime(r.started_at || r.created_at)}{describe ? ` · ${describe(r)}` : ""}
        </option>
      ))}
    </select>
  );
}

// Souhrn běhu pro výběr z historie.
export function runSummary(r) {
  if (r.status === "running") return "běží";
  if (r.status === "error") return "chyba";
  const s = r.summary || {};
  const bad = (s.fail || 0) + (s.error || 0);
  if (bad) return `${bad} chyb`;
  if (s.warn) return `${s.warn} varování`;
  return "OK";
}
