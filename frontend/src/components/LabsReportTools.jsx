// Report experiments moved out of Reports in Phase 5 (unproven: their numbers come from heuristics or rule-based text,
// not measured detection). Kept so nothing an owner relied on disappears; shown only on the Labs page.
import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { api } from "../api.js";
import ProtectedMedia from "./ProtectedMedia.jsx";
import { LabsBadge } from "./ui.jsx";

function Panel({ title, children, action }) {
  return (
    <section className="card card-pad space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold">{title}</h3>
          <LabsBadge />
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function AskYourShop() {
  const [question, setQuestion] = useState("What happened today?");
  const [res, setRes] = useState(null);
  const [asking, setAsking] = useState(false);
  const [err, setErr] = useState("");
  async function ask(e) {
    e.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    setErr("");
    try {
      setRes(await api.askCopilot(question));
    } catch (x) {
      setErr(x.message);
    } finally {
      setAsking(false);
    }
  }
  return (
    <Panel title="Ask about your shop (keyword search preview)">
      <p className="text-sm text-ink-soft">Matches words in your question against your events. It is not the assistant planned for a later phase.</p>
      <form onSubmit={ask} className="flex flex-wrap items-end gap-2">
        <label className="min-w-[12rem] flex-1">
          <span className="field-label">Question</span>
          <input className="input" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Show intrusion events today" />
        </label>
        <button type="submit" disabled={asking} className="btn btn-primary"><Search aria-hidden="true" size={16} /> {asking ? "Searching…" : "Ask"}</button>
      </form>
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      {res && (
        <div className="space-y-3 rounded-control bg-canvas p-3 text-sm" aria-live="polite">
          <p className="font-medium">{res.answer}</p>
          <p className="text-ink-muted">Source: {res.source} · {res.matched_events.length} matching event(s)</p>
          {res.matched_events.length > 0 && (
            <ul className="grid gap-3 sm:grid-cols-3">
              {res.matched_events.slice(0, 3).map((m) => (
                <li key={m.id} className="rounded-control border border-line bg-surface p-2">
                  {m.snapshot_url && <ProtectedMedia url={m.snapshot_url} alt={m.type} className="mb-1.5 aspect-video w-full rounded-[6px] object-cover" />}
                  <p className="font-medium">{m.camera_name} · {m.type}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Panel>
  );
}

export default function LabsReportTools() {
  const [waLang, setWaLang] = useState("en");
  const [period, setPeriod] = useState("daily");
  const [downloading, setDownloading] = useState(false);
  const daily = useQuery({ queryKey: ["dailyReport"], queryFn: api.dailyReport });
  const leak = useQuery({ queryKey: ["leakageScore"], queryFn: api.leakageScore });
  const wa = useQuery({ queryKey: ["whatsappPreview", waLang], queryFn: () => api.whatsappPreview(waLang) });
  const sum = useQuery({ queryKey: ["summaryReport", period], queryFn: () => api.summaryReport(period) });
  const r = daily.data?.report;
  const l = leak.data;

  async function reel() {
    setDownloading(true);
    try {
      await api.downloadBlob("/reports/highlights-reel", "camtrack_highlights_reel.mp4");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="space-y-4">
      <AskYourShop />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Suggested checks (rule-based text)">
          {r ? (
            <ul className="space-y-2 text-sm">
              {r.recommendations.map((rec, i) => <li key={i} className="rounded-control bg-canvas px-3 py-2">{rec}</li>)}
            </ul>
          ) : <p className="text-sm text-ink-muted">{daily.isError ? daily.error.message : "Loading…"}</p>}
        </Panel>
        <Panel title="Money-leakage score">
          {l ? (
            <div className="space-y-2 text-sm">
              <p>Till exceptions in 24 h: <b>{l.pos_exceptions_count}</b> · ₹{l.pos_exceptions_rupees}</p>
              {l.top_causes.length === 0 ? <p className="text-ink-muted">No events in the last 24 h.</p> : (
                <ul className="divide-y divide-line">
                  {l.top_causes.map((c, i) => <li key={i} className="flex justify-between py-1.5"><span>{c.cause}</span><b>{c.count}</b></li>)}
                </ul>
              )}
            </div>
          ) : <p className="text-sm text-ink-muted">{leak.isError ? leak.error.message : "Loading…"}</p>}
        </Panel>
      </div>
      <Panel title="60-second highlights reel"
        action={<button type="button" onClick={reel} disabled={downloading} className="btn btn-secondary"><Download aria-hidden="true" size={16} /> {downloading ? "Building MP4…" : "Download"}</button>}>
        <p className="text-sm text-ink-soft">Joins today&apos;s clips into one MP4.</p>
      </Panel>
      <Panel title="WhatsApp morning message (preview only, not sent)"
        action={(
          <label className="flex items-center gap-2 text-sm">
            <span>Language</span>
            <select className="input w-auto" value={waLang} onChange={(e) => setWaLang(e.target.value)}>
              <option value="en">English</option><option value="ta">தமிழ்</option><option value="hi">हिन्दी</option>
            </select>
          </label>
        )}>
        {wa.data ? <pre className="whitespace-pre-wrap rounded-control bg-canvas p-3 font-sans text-sm">{wa.data.message}</pre>
          : <p className="text-sm text-ink-muted">{wa.isError ? wa.error.message : "Loading…"}</p>}
      </Panel>
      <Panel title="Shift / daily / weekly summary (generated text)"
        action={(
          <div className="flex flex-wrap gap-2">
            <div role="group" aria-label="Summary period" className="flex rounded-control border border-line p-0.5">
              {["shift", "daily", "weekly"].map((p) => (
                <button key={p} type="button" aria-pressed={period === p} onClick={() => setPeriod(p)}
                  className={`min-h-[40px] rounded-[6px] px-3 text-sm capitalize ${period === p ? "bg-brand text-white" : "text-ink-soft"}`}>{p}</button>
              ))}
            </div>
            <button type="button" className="btn btn-secondary" onClick={() => api.downloadBlob(`/reports/summary?period=${period}&format=csv`, `camtrack_${period}.csv`)}>CSV</button>
          </div>
        )}>
        {sum.data ? <p className="rounded-control bg-canvas p-3 text-sm">{sum.data.narrative}</p>
          : <p className="text-sm text-ink-muted">{sum.isError ? sum.error.message : "Loading…"}</p>}
      </Panel>
    </div>
  );
}
