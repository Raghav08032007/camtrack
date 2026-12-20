import ProtectedMedia from "../components/ProtectedMedia.jsx";
import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";

export default function OwnerReportPage() {
  const [downloading, setDownloading] = useState(false);
  const [question, setQuestion] = useState("What happened today?");
  const [copilotRes, setCopilotRes] = useState(null);
  const [asking, setAsking] = useState(false);
  const [waLang, setWaLang] = useState("en");
  const [period, setPeriod] = useState("daily");

  const { data: repData, isLoading } = useQuery({
    queryKey: ["dailyReport"],
    queryFn: api.dailyReport,
  });
  const { data: sumData } = useQuery({
    queryKey: ["summaryReport", period],
    queryFn: () => api.summaryReport(period),
  });
  const { data: leakData } = useQuery({
    queryKey: ["leakageScore"],
    queryFn: api.leakageScore,
  });
  const { data: waData } = useQuery({
    queryKey: ["whatsappPreview", waLang],
    queryFn: () => api.whatsappPreview(waLang),
  });

  if (isLoading) {
    return <div className="p-10 text-center text-slate-500">Generating Daily Owner Report...</div>;
  }

  const r = repData?.report;
  const leak = leakData || { leakage_score: 0, total_rupees_at_risk: 0, top_causes: [] };
  if (!r) return null;

  async function handleDownloadReel() {
    setDownloading(true);
    try {
      await api.downloadBlob("/reports/highlights-reel", "camtrack_highlights_reel.mp4");
    } finally {
      setDownloading(false);
    }
  }

  async function handleAsk(e) {
    e.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    try {
      const res = await api.askCopilot(question);
      setCopilotRes(res);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-emerald-500 via-teal-500 to-cyan-600 p-6 text-white shadow-xl shadow-emerald-500/20">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="rounded-full bg-white/20 px-3 py-1 text-xs font-bold uppercase tracking-wider">
              Daily Owner Report · {r.business_type}
            </span>
            <h2 className="mt-2 text-2xl font-extrabold sm:text-3xl">{r.organization_name}</h2>
            <p className="mt-1 text-sm text-emerald-50">
              What happened, what it likely cost, and what to check today.
            </p>
          </div>
          <button
            onClick={handleDownloadReel}
            disabled={downloading}
            className="btn-3d rounded-xl bg-white px-5 py-2.5 text-sm font-bold text-emerald-700 shadow-lg"
          >
            {downloading ? "Building MP4..." : "🎬 Download 60s Highlights Reel"}
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Est. Value Protected</p>
          <p className="mt-2 text-3xl font-extrabold text-emerald-600">
            ₹{r.event_summary.estimated_rupees_protected}
          </p>
        </div>
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Money-Leakage Score</p>
          <p className="mt-2 text-3xl font-extrabold text-rose-600">
            {leak.leakage_score} <span className="text-sm font-semibold text-slate-400">/ 100</span>
          </p>
        </div>
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Cameras Online</p>
          <p className="mt-2 text-3xl font-extrabold text-indigo-600">
            {r.camera_summary.online} / {r.camera_summary.total}
          </p>
        </div>
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">24h Events</p>
          <p className="mt-2 text-3xl font-extrabold text-slate-900">{r.event_summary.total_24h}</p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6">
          <h3 className="text-base font-extrabold text-slate-900">What to Check Today</h3>
          <ul className="mt-3 space-y-2">
            {r.recommendations.map((rec, i) => (
              <li key={i} className="rounded-xl bg-indigo-50/70 px-4 py-3 text-sm font-semibold text-slate-800">
                {rec}
              </li>
            ))}
          </ul>
        </div>

        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6">
          <h3 className="text-base font-extrabold text-slate-900">Top Leakage Causes (24h)</h3>
          {leak.top_causes.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">No leakage events recorded in the last 24h.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {leak.top_causes.map((c, idx) => (
                <li key={idx} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5 text-xs font-bold">
                  <span className="text-slate-700">
                    {c.cause} ({c.count}x)
                  </span>
                  <span className="text-rose-600">₹{c.rupees}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Phase 3: Ask Your Shop Copilot */}
      <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6 space-y-4">
        <div>
          <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
            Phase 3 · Ask Your Shop Copilot
          </span>
          <h3 className="mt-1 text-base font-extrabold text-slate-900">
            Search &amp; ask anything about your cameras in plain language
          </h3>
        </div>
        <form onSubmit={handleAsk} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. Show intrusion events today"
            className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={asking}
            className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2 text-xs font-bold text-white"
          >
            {asking ? "Searching..." : "Ask Copilot"}
          </button>
        </form>
        {copilotRes && (
          <div className="space-y-3 rounded-2xl border border-indigo-100 bg-indigo-50/50 p-4 text-xs">
            <p className="font-bold text-slate-900">{copilotRes.answer}</p>
            <p className="text-[11px] text-slate-500">
              Source: {copilotRes.source} · {copilotRes.matched_events.length} matching clip(s)
            </p>
            {copilotRes.matched_events.length > 0 && (
              <div className="grid gap-3 sm:grid-cols-3">
                {copilotRes.matched_events.slice(0, 3).map((m) => (
                  <div key={m.id} className="rounded-xl border border-slate-200 bg-white p-2">
                    {m.snapshot_url && (
                      <ProtectedMedia url={m.snapshot_url} alt={m.type} className="mb-1.5 aspect-video w-full rounded-lg object-cover" />
                    )}
                    <p className="font-bold text-slate-800">{m.camera_name} · {m.type}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Phase 6: WhatsApp Business Utility Template Preview */}
      {waData && (
        <div className="glass-panel card-3d rounded-2xl border border-emerald-200 p-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-emerald-700">
                Phase 6 · WhatsApp Utility Report Preview (~₹{waData.estimated_cost_inr}/msg)
              </span>
              <h3 className="text-base font-extrabold text-slate-900">Morning Owner Message</h3>
            </div>
            <select
              value={waLang}
              onChange={(e) => setWaLang(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-bold"
            >
              <option value="en">English</option>
              <option value="ta">Tamil (தமிழ்)</option>
              <option value="hi">Hindi (हिन्दी)</option>
            </select>
          </div>
          <pre className="whitespace-pre-wrap rounded-2xl bg-emerald-50/70 p-4 font-sans text-xs font-semibold text-slate-800">
            {waData.message}
          </pre>
        </div>
      )}

      {/* Phase 8: Peak Multi-Level Summarization */}
      {sumData && (
        <div className="glass-panel card-3d rounded-2xl border border-indigo-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                Phase 8 · Executive Multi-Period Summary
              </span>
              <h3 className="text-base font-extrabold text-slate-900">Shift / Daily / Weekly Rollup</h3>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {["shift", "daily", "weekly"].map((p) => (
                <button
                  key={p}
                  onClick={() => setPeriod(p)}
                  className={`rounded-xl px-3 py-1.5 text-xs font-bold capitalize ${
                    period === p ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white text-slate-600"
                  }`}
                >
                  {p}
                </button>
              ))}
              <button
                onClick={() => api.downloadBlob(`/reports/summary?period=${period}&format=csv`, `camtrack_${period}.csv`)}
                className="btn-3d rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-bold text-indigo-700"
              >
                Export CSV
              </button>
            </div>
          </div>
          <p className="rounded-2xl bg-slate-50 p-4 text-sm font-semibold text-slate-800">{sumData.narrative}</p>
        </div>
      )}
    </div>
  );
}
