// Volání backendu. Přihlášení řeší prohlížeč (HTTP Basic), fetch posílá uložené údaje sám.
import { useCallback, useEffect, useRef, useState } from "react";

export async function api(path, options = {}) {
  // location.origin nemá jméno a heslo: relativní URL by je zdědila z adresy typu https://user:pass@host/
  // a fetch by ji odmítl.
  const res = await fetch(`${window.location.origin}/api${path}`, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail ? String(data.detail) : `HTTP ${res.status}`);
  return data;
}

// Načte data a volitelně je obnovuje (intervalMs), dokud je komponenta zobrazená.
export function useApi(path, intervalMs = 0) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const pathRef = useRef(path);
  pathRef.current = path;

  const reload = useCallback(async () => {
    if (!pathRef.current) return;
    try {
      setData(await api(pathRef.current));
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    setData(null);
    reload();
    if (!intervalMs) return undefined;
    const id = setInterval(reload, intervalMs);
    return () => clearInterval(id);
  }, [path, intervalMs, reload]);

  return { data, error, reload };
}

// Čeká na dokončení úlohy (běh cert-check, vyšetřování): ptá se každé 3 s (spec 50).
export async function pollUntilDone(path, onUpdate, intervalMs = 3000) {
  for (;;) {
    const item = await api(path);
    onUpdate?.(item);
    if (item.status !== "running") return item;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}
