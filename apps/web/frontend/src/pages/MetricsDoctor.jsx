import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Lock, Plus } from "lucide-react";

import { api, useApi } from "../api.js";
import { ChatThread } from "../chat.jsx";
import { CONFIDENCE, PAGES, ago, rootCauseLabel } from "../format.js";
import { PageHead, StatusIcon } from "../ui.jsx";
import MeasurePanel from "./MeasurePanel.jsx";

// Dotazy, na které umí agent radar odpovědět na demo prostředí (spec 42, „Hotovo, když“).
const EXAMPLES = [
  "Proč checkout nedává metriky?",
  "Proč payments nedává metriky?",
  "Proč pay.gphoenix.eu hází SSL chybu?",
  "Za jak dlouho vyprší status.gphoenix.eu?",
  "Proč logs.gphoenix.eu hlásí chybu certifikátu?",
  "Co znamená ResolvedRefs=False u listeneru?",
];
const CONF_STATUS = { high: "pass", medium: "warn", low: "fail" };

function threadStatus(t) {
  if (t.status === "running") return "running";
  if (t.status === "error") return "error";
  return CONF_STATUS[t.confidence] || "skip";
}

// URL: ?thread=<id> vybrané vlákno, ?q=<dotaz>[&agent=scrape-investigator][&send=1] nový dotaz
// (send=1 ho rovnou odešle, např. „Proč?“ ve Sběru metrik), ?id=<vyšetřování> starší odkazy.
function Chat() {
  const [params, setParams] = useSearchParams();
  const { data: threads, reload } = useApi("/chat");
  const threadId = params.get("thread");
  const q = params.get("q");
  const agent = params.get("agent") === "scrape-investigator" ? "scrape-investigator" : "radar";
  const [seed, setSeed] = useState(null);
  const seeded = useRef(null);

  const setThreadId = useCallback(
    (id) => setParams(id ? { thread: id } : { new: "1" }, { replace: !!id && !threadId }),
    [setParams, threadId],
  );

  // Starší odkaz ?id=… (vyšetřování) → jeho vlákno.
  useEffect(() => {
    const id = params.get("id");
    if (!id) return;
    api(`/chat/${id}`)
      .then((m) => setParams({ thread: m.thread_id }, { replace: true }))
      .catch(() => setParams({}, { replace: true }));
  }, [params, setParams]);

  // Bez výběru ukaž poslední vlákno.
  useEffect(() => {
    if (!threadId && !q && !params.get("new") && !params.get("id") && threads?.length) {
      setParams({ thread: threads[0].thread_id }, { replace: true });
    }
  }, [threads, threadId, q, params, setParams]);

  // ?send=1: dotaz odešli jednou jako nové vlákno.
  useEffect(() => {
    if (q && params.get("send") && seeded.current !== q) {
      seeded.current = q;
      setSeed({ message: q, agent, at: Date.now() });
    }
  }, [q, params, agent]);

  return (
    <div className="split">
      <aside className="card history">
        <button className="list-item clickable new-q" onClick={() => setParams({ new: "1" })}>
          <Plus size={16} /> Nové vlákno
        </button>
        <ul className="list">
          {(threads || []).map((t) => (
            <li
              key={t.thread_id}
              className={`list-item clickable ${t.thread_id === threadId ? "selected" : ""}`}
              onClick={() => setParams({ thread: t.thread_id })}
            >
              <StatusIcon status={threadStatus(t)} title={t.confidence ? CONFIDENCE[t.confidence] : undefined} />
              <div className="grow">
                <div className="title" title={t.title}>{t.title}</div>
                <div className="meta">
                  {t.root_cause ? `${rootCauseLabel(t.root_cause)} · ` : ""}
                  {PAGES[t.page] || (t.agent === "scrape-investigator" ? "Měřený agent" : "Agent")}
                  {t.messages > 1 ? ` · ${t.messages} dotazy` : ""} · {ago(t.updated_at)}
                </div>
              </div>
            </li>
          ))}
          {threads && !threads.length ? <li className="empty">Zatím žádné dotazy.</li> : null}
        </ul>
      </aside>

      <div className="card chat-card">
        <ChatThread
          threadId={threadId}
          setThreadId={setThreadId}
          page="agent"
          agent={agent}
          examples={EXAMPLES}
          seed={seed}
          draft={!params.get("send") ? q : null}
          onChange={reload}
        />
      </div>
    </div>
  );
}

export default function MetricsDoctor() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "mereni" ? "measure" : "chat";

  return (
    <>
      <PageHead
        title="Agent"
        info="AI agent (Kagent) odpovídá na dotazy k metrikám, certifikátům a poruchám. Sám projde Kubernetes, Prometheus, síťové toky v Hubble a kontroly certifikátů a vrátí příčinu s důkazy. Má jen práva ke čtení. Měření pošle měřenému agentovi otázky z testovacích scénářů a porovná odpovědi se správnou příčinou."
      >
        <span className="pill" title="Agent v clusteru nic nemění"><Lock /> jen čtení</span>
        <div className="segmented">
          <button className={tab === "chat" ? "on" : ""} onClick={() => setParams({})}>Chat</button>
          <button className={tab === "measure" ? "on" : ""} onClick={() => setParams({ tab: "mereni" })}>Měření</button>
        </div>
      </PageHead>
      {tab === "measure" ? <MeasurePanel /> : <Chat />}
    </>
  );
}
