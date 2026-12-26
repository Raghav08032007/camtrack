// Phase 6: the assistant on every page. It answers only from CamTrack's own data (server tools), shows the pages its
// numbers come from, and says so when it does not know. Phase 7: it drafts rules from the owner's words; a draft is
// saved only when the owner presses Save (RuleDraftCard), and every save can be undone.
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import { Info, MessageCircle, Send, X } from "lucide-react";
import { api } from "../api.js";
import { useLang } from "../i18n/index.jsx";
import RuleDraftCard from "./RuleDraftCard.jsx";

const AssistantContext = createContext({ open: () => {} });

export function useAssistant() {
  return useContext(AssistantContext);
}

// Starter questions for the page the owner is on (keys in i18n: asst.q.*).
const SUGGEST = {
  "/": ["cams", "today", "next"],
  "/live": ["cams", "last"],
  "/events": ["last", "look", "false"],
  "/reports": ["busiest", "false", "today"],
  "/rules": ["rulesOn", "ruleFalse"],
  "/sites": ["cams", "addCam", "next"],
  "/settings": ["telegram", "next"],
};

function suggestionsFor(path) {
  const key = Object.keys(SUGGEST).filter((p) => (p === "/" ? path === "/" : path.startsWith(p)))[0];
  return SUGGEST[key] || ["today", "cams", "next"];
}

export function AssistantProvider({ children }) {
  const [state, setState] = useState({ open: false, ask: null, eventId: null, seq: 0 });
  const openerRef = useRef(null);
  const open = useCallback((opts = {}) => {
    openerRef.current = document.activeElement; // before the Ask button hides, so focus can return to it
    setState((s) => ({ open: true, ask: opts.question || null, eventId: opts.eventId || null, seq: s.seq + 1 }));
  }, []);
  const close = useCallback(() => setState((s) => ({ ...s, open: false, ask: null })), []);
  const value = useMemo(() => ({ open }), [open]);
  return (
    <AssistantContext.Provider value={value}>
      {children}
      <AssistantButton hidden={state.open} onOpen={() => open()} />
      {state.open && <AssistantPanel key={state.seq} ask={state.ask} eventId={state.eventId} onClose={close}
        openerRef={openerRef} />}
    </AssistantContext.Provider>
  );
}

function AssistantButton({ hidden, onOpen }) {
  const { t } = useLang();
  // Hidden, not removed, while the panel is open: closing the panel returns focus to this button.
  return (
    <button type="button" onClick={onOpen} aria-haspopup="dialog" data-testid="assistant-open"
      className={`${hidden ? "hidden" : ""} btn btn-primary fixed bottom-[calc(56px+env(safe-area-inset-bottom)+12px)] right-4 z-40 rounded-full px-4 shadow-float lg:bottom-6 lg:right-6`}>
      <MessageCircle aria-hidden="true" size={20} /> {t("asst.button")}
    </button>
  );
}

// The conversation lives here and is kept while the app is open (it is gone after a reload or logout).
const history = [];

export function clearAssistantHistory() {
  history.splice(0, history.length);
}

function AssistantPanel({ ask, eventId, onClose, openerRef }) {
  const { lang, t } = useLang();
  const loc = useLocation();
  const [messages, setMessages] = useState(() => [...history]);
  const [text, setText] = useState("");
  const panelRef = useRef(null);
  const inputRef = useRef(null);
  const endRef = useRef(null);
  const restoreFocus = useRef(true);
  const status = useQuery({ queryKey: ["assistant-status"], queryFn: api.assistantStatus, staleTime: 60_000 });

  const chat = useMutation({
    mutationFn: (q) => api.assistantChat({
      question: q.question, lang,
      page: { path: loc.pathname, ...(q.eventId ? { event_id: q.eventId } : {}) },
      history: messages.filter((m) => !m.error).slice(-6).map((m) => ({ role: m.role, text: m.text })),
    }),
    onSuccess: (res, vars) => push({ role: "assistant", text: res.answer, sources: res.sources || [], refused: res.refused,
      provider: res.provider, draft: res.draft || null, requestText: vars.question }),
    onError: (err) => push({ role: "assistant", text: err.message || t("asst.error"), error: true }),
  });

  function push(msg) {
    setMessages((m) => {
      const next = [...m, msg];
      history.splice(0, history.length, ...next.slice(-20));
      return next;
    });
  }

  function send(question, evId = null) {
    const q = question.trim();
    if (!q || chat.isPending) return;
    push({ role: "user", text: q });
    setText("");
    chat.mutate({ question: q, eventId: evId });
  }

  // Opened with a question ("Explain this alert"): ask it straight away.
  useEffect(() => {
    if (ask) send(ask, eventId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [messages, chat.isPending]);

  useEffect(() => {
    const opener = openerRef.current;
    inputRef.current?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
      if (e.key !== "Tab" || !panelRef.current) return;
      const items = [...panelRef.current.querySelectorAll("a[href], button:not([disabled]), input:not([disabled])")]
        .filter((el) => el.offsetParent !== null);
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      // Wait one frame: the Ask button becomes visible again in the same update that closes the panel.
      if (restoreFocus.current && opener && document.contains(opener)) requestAnimationFrame(() => opener.focus?.());
    };
  }, [onClose, openerRef]);

  const provider = status.data?.active;
  const providerText = provider === "claude" ? t("asst.byCloud") : provider === "local" ? t("asst.byLocal") : t("asst.byBuiltin");

  return (
    <div className="fixed inset-0 z-[70]" role="dialog" aria-modal="true" aria-labelledby="assistant-title" data-testid="assistant-panel">
      <button type="button" aria-label={t("nav.close")} onClick={onClose} tabIndex={-1}
        className="scrim-enter absolute inset-0 h-full w-full cursor-default bg-ink/40" />
      <div ref={panelRef}
        className="sheet-enter absolute inset-x-0 bottom-0 flex max-h-[88vh] flex-col rounded-t-2xl bg-surface shadow-float lg:inset-y-0 lg:left-auto lg:right-0 lg:max-h-none lg:w-[420px] lg:rounded-none">
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <h2 id="assistant-title" className="font-semibold text-ink">{t("asst.title")}</h2>
            <p className="text-xs text-ink-muted">{providerText}</p>
          </div>
          <button type="button" onClick={onClose} className="btn btn-ghost min-w-touch px-2" aria-label={t("nav.close")}>
            <X aria-hidden="true" size={20} />
          </button>
        </div>

        <div role="log" aria-label={t("asst.title")} className="flex-1 space-y-3 overflow-y-auto overscroll-contain px-4 py-3" data-testid="assistant-log">
          {messages.length === 0 && (
            <p className="text-sm text-ink-soft">{t("asst.intro")}</p>
          )}
          {messages.map((m, i) => <Message key={i} m={m} onPick={(q) => send(q)}
            onLink={() => { restoreFocus.current = false; onClose(); }} />)}
          {chat.isPending && <p className="text-sm text-ink-muted" role="status">{t("asst.thinking")}</p>}
          <div ref={endRef} />
        </div>

        <div className="border-t border-line px-4 pb-[calc(0.75rem+env(safe-area-inset-bottom))] pt-3">
          <div className="mb-2 flex flex-wrap gap-2" aria-label={t("asst.suggestions")} role="group">
            {suggestionsFor(loc.pathname).map((k) => (
              <button key={k} type="button" className="btn btn-sm btn-secondary" disabled={chat.isPending}
                onClick={() => send(t(`asst.q.${k}`))}>{t(`asst.q.${k}`)}</button>
            ))}
          </div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            <label htmlFor="assistant-input" className="sr-only">{t("asst.label")}</label>
            <input id="assistant-input" ref={inputRef} value={text} onChange={(e) => setText(e.target.value)}
              maxLength={500} autoComplete="off" enterKeyHint="send" placeholder={t("asst.placeholder")}
              className="input min-h-touch flex-1" data-testid="assistant-input" />
            <button type="submit" className="btn btn-primary min-w-touch px-3" disabled={!text.trim() || chat.isPending}
              aria-label={t("asst.send")}>
              <Send aria-hidden="true" size={18} />
            </button>
          </form>
          <p className="mt-2 text-xs text-ink-muted">{t("asst.footer")}</p>
        </div>
      </div>
    </div>
  );
}

function Message({ m, onLink, onPick }) {
  const { t } = useLang();
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-card bg-brand px-3 py-2 text-sm text-white">{m.text}</p>
      </div>
    );
  }
  return (
    <div className="max-w-[92%] space-y-2" data-testid="assistant-answer">
      <p className={`rounded-card border px-3 py-2 text-sm ${m.refused || m.error ? "border-line bg-canvas text-ink-soft" : "border-line bg-surface text-ink"}`}>
        {(m.refused || m.error) && <Info aria-hidden="true" size={14} className="mr-1 inline-block align-[-2px] text-ink-muted" />}
        {m.text}
      </p>
      {m.draft && <RuleDraftCard draft={m.draft} requestText={m.requestText} onPick={onPick} onLink={onLink} />}
      {m.sources?.length > 0 && !m.draft && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className="text-ink-muted">{t("asst.sources")}</span>
          {m.sources.map((s) => (
            <Link key={s.href} to={s.href} onClick={onLink} className="font-medium text-brand underline underline-offset-2">
              {s.label}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
