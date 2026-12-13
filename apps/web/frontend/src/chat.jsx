// Chat s agentem (spec 51): boční panel na stránkách modulů a celá stránka Agent.
// Každá zpráva je vyšetřování v backendu (POST /api/chat), vlákno drží thread_id (A2A contextId).
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Bot, ChevronDown, ChevronRight, Eye, Lightbulb, MessageCircle, Plus, Send, X } from "lucide-react";

import { api } from "./api.js";
import { CONFIDENCE, answerText, fmtTime, rootCauseLabel } from "./format.js";
import { ProposalCard } from "./proposal.jsx";

const POLL_MS = 1500;

// Inline renders `code` spans of one line of the answer. React escapes the text, so no HTML from the agent runs.
function Inline({ text }) {
  return text.split(/(`[^`]+`)/).map((part, i) =>
    part.startsWith("`") && part.endsWith("`") && part.length > 2 ? <code key={i}>{part.slice(1, -1)}</code> : part
  );
}

// AnswerText shows the short structured answer of the agent: the first sentence, section names ending with a colon
// (for example "Zjištěné problémy:") in bold, lines starting with "- " or "• " as a list, other lines as paragraphs.
function AnswerText({ text }) {
  if (!text) return null;
  const blocks = [];
  let items = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const bullet = line.match(/^[-•*]\s+(.*)$/);
    if (bullet) {
      if (!items) { items = []; blocks.push({ kind: "list", items }); }
      items.push(bullet[1]);
      continue;
    }
    items = null;
    if (!line) continue;
    const heading = line.length <= 40 && line.endsWith(":");
    blocks.push({ kind: heading ? "heading" : "para", text: heading ? line.slice(0, -1) : line });
  }
  return (
    <div className="msg-text">
      {blocks.map((b, i) =>
        b.kind === "list" ? (
          <ul key={i}>{b.items.map((t, j) => <li key={j}><Inline text={t} /></li>)}</ul>
        ) : b.kind === "heading" ? (
          <div key={i} className="msg-h">{b.text}</div>
        ) : (
          <p key={i}><Inline text={b.text} /></p>
        )
      )}
    </div>
  );
}

// Zprávy vlákna, průběžné obnovování běžících a odeslání dotazu.
function useThread(threadId, setThreadId, onChange) {
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const created = useRef(null); // vlákno právě založené odesláním: nenačítat znovu (drží optimistickou zprávu)
  const changeRef = useRef(onChange);
  changeRef.current = onChange;

  useEffect(() => {
    setError(null);
    if (!threadId) { setMessages([]); return undefined; }
    if (created.current === threadId) { created.current = null; return undefined; }
    let alive = true;
    api(`/chat?thread_id=${encodeURIComponent(threadId)}`)
      .then((list) => alive && setMessages(list))
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [threadId]);

  const running = messages.filter((m) => m.status === "running").map((m) => m.id).join(",");
  useEffect(() => {
    if (!running) return undefined;
    let alive = true;
    const timer = setInterval(async () => {
      for (const id of running.split(",")) {
        try {
          const m = await api(`/chat/${id}`);
          if (!alive) return;
          setMessages((list) => list.map((x) => (x.id === id ? m : x)));
          if (m.status !== "running") changeRef.current?.(m);
        } catch (e) {
          if (alive) setError(e.message);
        }
      }
    }, POLL_MS);
    return () => { alive = false; clearInterval(timer); };
  }, [running]);

  const send = useCallback(async ({ message, page, context, agent, newThread = false }) => {
    const thread = newThread ? null : threadId;
    setError(null);
    setSending(true);
    try {
      const r = await api("/chat", { method: "POST", body: { message, page, context, agent, thread_id: thread || null } });
      const pending = { id: r.id, thread_id: r.thread_id, question: message, status: "running", steps: [], page, agent };
      setMessages((list) => [...(thread ? list : []), pending]);
      if (!thread) {
        created.current = r.thread_id;
        setThreadId(r.thread_id);
      }
      changeRef.current?.();
      return r;
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setSending(false);
    }
  }, [threadId, setThreadId]);

  // Znovu načte jednu zprávu (např. po „Vrátit“ u přidané domény) a dá vědět stránce.
  const refresh = useCallback(async (id) => {
    try {
      const m = await api(`/chat/${id}`);
      setMessages((list) => list.map((x) => (x.id === id ? m : x)));
      changeRef.current?.(m);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  return { messages, error, send, refresh, busy: sending || !!running };
}

function Steps({ steps }) {
  return (
    <ol className="timeline">
      {steps.map((s, i) => (
        <li key={i}>
          <span className="n">{s.n || i + 1}</span>
          <div><code className="tool">{s.tool}</code> {s.observation}</div>
        </li>
      ))}
    </ol>
  );
}

// Karta diagnózy: příčina, jistota, doporučení; kroky a důkazy rozbalitelné.
// compact = jen kroky (u návrhu testu je hlavní karta návrhu).
export function DiagnosisCard({ m, compact = false }) {
  const [open, setOpen] = useState(false);
  const d = m.diagnosis || {};
  const steps = m.steps || d.steps || [];
  const subject = d.subject?.host || (d.subject?.name ? `${d.subject.namespace}/${d.subject.name}` : null);
  const hasMore = steps.length || d.evidence?.length;
  if (compact && !hasMore) return null;
  return (
    <div className={`diag ${compact ? "compact" : ""}`}>
      {d.root_cause && !compact ? (
        <div className="diag-head">
          <span className="diag-title">{rootCauseLabel(d.root_cause)}</span>
          {d.confidence ? <span className={`pill ${d.confidence}`}>{CONFIDENCE[d.confidence]}</span> : null}
          {subject ? <span className="faint mono">{subject}</span> : null}
        </div>
      ) : null}
      {d.recommendation && !compact ? <div className="reco"><Lightbulb /><div>{d.recommendation}</div></div> : null}
      {hasMore ? (
        <div>
          <button className="btn btn-ghost btn-sm" onClick={() => setOpen(!open)}>
            {open ? <ChevronDown /> : <ChevronRight />} Kroky ({steps.length})
            <span className="faint">· {m.duration_s ?? "?"} s</span>
          </button>
          {open ? (
            <div className="stack" style={{ gap: 8, marginTop: 6 }}>
              {steps.length ? <Steps steps={steps} /> : null}
              {(d.evidence || []).map((e, i) => (
                <div key={i} className="mono muted">[{e.source}] {e.query} → {e.result}</div>
              ))}
              <div className="faint">
                {m.agent && m.agent !== "radar" ? `${m.agent} · ` : ""}{m.model || "model ?"} · {fmtTime(m.finished_at)}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// Co web po odpovědi sám přidal do sledovaných (spec 52), s možností vrátit.
const AUTO_LABEL = { host: "sledovaných domén", service: "sledovaných služeb" };

function AutoAdded({ items, onUndo }) {
  const [undoing, setUndoing] = useState(null);
  if (!items?.length) return null;
  return items.map((a) => {
    const name = a.kind === "host" ? a.host : `${a.namespace}/${a.service}`;
    const undo = async () => { setUndoing(name); await onUndo(a); setUndoing(null); };
    return (
      <div className="note auto-added" key={`${a.kind}-${name}`}>
        <Eye />
        {a.watched === false ? (
          <span className="faint">Odebráno ze {AUTO_LABEL[a.kind]}: {name}</span>
        ) : (
          <span>
            Přidáno do {AUTO_LABEL[a.kind]}: <b>{name}</b>{" · "}
            <button className="link-btn" onClick={undo} disabled={undoing === name}>Vrátit</button>
          </span>
        )}
      </div>
    );
  });
}

async function undoAutoAdded(a) {
  const path = a.kind === "host"
    ? `/cert/hosts/${encodeURIComponent(a.host)}`
    : `/metrics/services/${encodeURIComponent(a.namespace)}/${encodeURIComponent(a.service)}`;
  try { await api(path, { method: "DELETE" }); } catch { /* už se nesleduje */ }
}

function AgentMessage({ m, actions, onRefresh }) {
  let body;
  if (m.status === "running") {
    body = (
      <div className="chat-running">
        <div className="row-title"><span className="scan sm" /><span className="muted">Agent prověřuje…</span></div>
        {m.steps?.length ? <Steps steps={m.steps} /> : null}
      </div>
    );
  } else if (m.status === "error") {
    body = <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{m.error}</span></div>;
  } else {
    body = (
      <>
        <AnswerText text={answerText(m.answer) || m.diagnosis?.summary} />
        {m.chaos_proposal ? <ProposalCard proposal={m.chaos_proposal} actions={actions} /> : null}
        {m.diagnosis ? <DiagnosisCard m={m} compact={!!m.chaos_proposal} /> : null}
        <AutoAdded items={m.auto_added} onUndo={async (a) => { await undoAutoAdded(a); await onRefresh?.(m.id); }} />
      </>
    );
  }
  return (
    <div className="msg-agent">
      <span className="avatar"><Bot /></span>
      <div className="grow">{body}</div>
    </div>
  );
}

function Composer({ onSend, disabled, draft, placeholder }) {
  const [text, setText] = useState(draft || "");
  useEffect(() => { if (draft) setText(draft); }, [draft]);
  const submit = (e) => {
    e?.preventDefault();
    const value = text.trim();
    if (value.length < 2 || disabled) return;
    onSend(value);
    setText("");
  };
  return (
    <form className="chat-composer" onSubmit={submit}>
      <textarea
        className="textarea" rows={1} placeholder={placeholder || "Zeptejte se…"} aria-label="Dotaz pro agenta" value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }}
      />
      <button className="btn btn-primary" type="submit" disabled={disabled || text.trim().length < 2} title="Enter">
        <Send />
      </button>
    </form>
  );
}

// Vlákno chatu: zprávy, příklady (prázdné vlákno) a pole pro dotaz.
// seed = {message, at, page?, agent?}: odešle se jednou jako nové vlákno (např. „Zeptat se“ u scénáře).
// actions = {onSaved, onStarted}: co stránka udělá po uložení / spuštění testu z návrhu agenta (spec 61).
export function ChatThread({
  threadId, setThreadId, page, context, examples, agent = "radar", seed, draft, onChange, actions, placeholder,
}) {
  const { messages, error, send, refresh, busy } = useThread(threadId, setThreadId, onChange);
  const bodyRef = useRef(null);
  const lastSeed = useRef(null);

  useEffect(() => {
    if (!seed || lastSeed.current === seed.at) return;
    lastSeed.current = seed.at;
    send({ message: seed.message, page: seed.page || page, context: seed.context ?? context, agent: seed.agent || agent, newThread: true });
  }, [seed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const el = bodyRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const ask = (message) => send({ message, page, context, agent });

  return (
    <>
      <div className="chat-body" ref={bodyRef}>
        {messages.map((m) => (
          <div key={m.id} className="stack" style={{ gap: 10 }}>
            <div className="msg-user">{m.question}</div>
            <AgentMessage m={m} actions={actions} onRefresh={refresh} />
          </div>
        ))}
        {!messages.length && !threadId ? (
          <div className="chat-empty">
            <MessageCircle />
            {examples?.length ? (
              <div className="chips">
                {examples.map((q) => <button key={q} className="chip" onClick={() => ask(q)} disabled={busy}>{q}</button>)}
              </div>
            ) : null}
          </div>
        ) : null}
        {error ? <div className="banner warn" style={{ margin: 0 }}><AlertTriangle /><span className="grow">{error}</span></div> : null}
      </div>
      <div className="chat-foot">
        {agent !== "radar" && !messages.length ? <div className="faint" style={{ marginBottom: 6 }}>Agent: {agent}</div> : null}
        <Composer onSend={ask} disabled={busy} draft={draft} placeholder={placeholder} />
      </div>
    </>
  );
}

// Stav bočního panelu pro stránku: open(dotaz?) otevře panel, s dotazem rovnou založí nové vlákno.
// openNew() otevře prázdné nové vlákno (příklady jako čipy), např. „Nový test“ na Poruše.
export function useAgentChat() {
  const [state, setState] = useState({ open: false, seed: null, fresh: null });
  const open = useCallback((message, extra = {}) => {
    setState((s) => ({ ...s, open: true, seed: message ? { message, at: Date.now(), ...extra } : null }));
  }, []);
  const openNew = useCallback(() => setState({ open: true, seed: null, fresh: Date.now() }), []);
  const close = useCallback(() => setState((s) => ({ ...s, open: false })), []);
  return { ...state, open, openNew, close, isOpen: state.open };
}

export function AskButton({ onClick }) {
  return (
    <button className="btn" onClick={onClick} title="Zeptat se agenta na to, co je na stránce">
      <MessageCircle /> Zeptat se
    </button>
  );
}

// Po přepnutí dat (spec 52) patří uložená vlákna jinému profilu: zapomenout.
export function forgetStoredThreads() {
  try {
    Object.keys(sessionStorage).filter((k) => k.startsWith("radar-chat-")).forEach((k) => sessionStorage.removeItem(k));
  } catch { /* bez úložiště nic */ }
}

function storedThread(page) {
  try { return sessionStorage.getItem(`radar-chat-${page}`) || null; } catch { return null; }
}

// Boční panel s chatem. Vlákno si pamatuje pro stránku (sessionStorage), „Nové“ začne znovu.
// onChange(zpráva?) = odeslání nebo dokončení odpovědi (stránka si např. načte nově sledované domény).
export function AgentChat({ chat, page, context, examples, actions, placeholder, onChange }) {
  const [threadId, setThreadIdState] = useState(() => storedThread(page));
  const setThreadId = useCallback((id) => {
    setThreadIdState(id);
    try {
      if (id) sessionStorage.setItem(`radar-chat-${page}`, id);
      else sessionStorage.removeItem(`radar-chat-${page}`);
    } catch { /* bez úložiště jen v paměti */ }
  }, [page]);

  useEffect(() => { if (chat.fresh) setThreadId(null); }, [chat.fresh, setThreadId]);

  useEffect(() => {
    if (!chat.isOpen) return undefined;
    const onKey = (e) => { if (e.key === "Escape") chat.close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chat]);

  return (
    <aside className={`chat-panel ${chat.isOpen ? "open" : ""}`} aria-hidden={!chat.isOpen}>
      <div className="chat-head">
        <span className="avatar"><Bot /></span>
        <b className="grow">Agent</b>
        <button className="icon-btn" onClick={() => setThreadId(null)} title="Nové vlákno"><Plus /></button>
        <button className="icon-btn" onClick={chat.close} title="Zavřít (Esc)"><X /></button>
      </div>
      {chat.isOpen || threadId ? (
        <ChatThread
          threadId={threadId} setThreadId={setThreadId} page={page} context={context}
          examples={examples} seed={chat.seed} actions={actions} placeholder={placeholder} onChange={onChange}
        />
      ) : null}
    </aside>
  );
}
