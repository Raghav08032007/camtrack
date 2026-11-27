import React, { useCallback, useEffect, useState } from "react";
import { askShopCopilot, fetchDailyReport, fetchLeakageScore, highlightsReelUrl } from "../api.js";

export default function OwnerReport() {
  const [report, setReport] = useState(null);
  const [leakage, setLeakage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [question, setQuestion] = useState("What happened today?");
  const [copilotRes, setCopilotRes] = useState(null);
  const [asking, setAsking] = useState(false);

  const load = useCallback(async () => {
    try {
      const [repRes, leakRes] = await Promise.all([fetchDailyReport(), fetchLeakageScore()]);
      setReport(repRes.report);
      setLeakage(leakRes);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleAsk(e) {
    e.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    try {
      const res = await askShopCopilot(question);
      setCopilotRes(res);
    } finally {
      setAsking(false);
    }
  }

  if (loading && !report) {
    return <div className="p-10 text-center text-slate-500">Generating Daily Owner Report...</div>;
  }

  if (!report) return null;

  const { camera_summary: cams, event_summary: evts } = report;

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="relative overflow-hidden rounded-3xl border border-emerald-100 bg-gradient-to-br from-emerald-500 via-teal-500 to-cyan-600 p-6 text-white shadow-xl shadow-emerald-500/20">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="inline-flex rounded-full bg-white/20 px-3 py-1 text-xs font-bold uppercase tracking-wider">
              Daily Owner Report · {report.business_type}
            </span>
            <h2 className="mt-2 text-2xl font-extrabold sm:text-3xl">{report.business_name}</h2>
            <p className="mt-1 text-sm text-emerald-50">
              What happened, what it likely cost, and what to check today.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={highlightsReelUrl()}
              download
              className="btn-3d rounded-xl border border-white/30 bg-white/15 px-4 py-2 text-sm font-bold text-white backdrop-blur-md hover:bg-white/25"
            >
              🎬 Download 60s Highlights Reel (MP4)
            </a>
            <button
              onClick={load}
              className="btn-3d rounded-xl bg-white px-4 py-2 text-sm font-bold text-emerald-700 shadow-md"
            >
              Refresh Report
            </button>
          </div>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Est. Value Protected (24h)</p>
          <p className="mt-2 text-3xl font-extrabold text-emerald-600">₹{evts.estimated_rupees_protected}</p>
          <p className="mt-1 text-xs text-slate-500">Excludes alerts marked false alarm</p>
        </div>

        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Camera Health</p>
          <p className="mt-2 text-3xl font-extrabold text-indigo-600">
            {cams.ok} / {cams.total}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {cams.degraded} degraded · {cams.offline} offline
          </p>
        </div>

        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">24h Detections</p>
          <p className="mt-2 text-3xl font-extrabold text-slate-900">{evts.total_24h}</p>
          <p className="mt-1 text-xs text-slate-500">
            {evts.zone_intrusions} zone alerts · {evts.motion_events} motion
          </p>
        </div>

        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">DPDP Privacy Redactions</p>
          <p className="mt-2 text-3xl font-extrabold text-fuchsia-600">{evts.faces_blurred}</p>
          <p className="mt-1 text-xs text-slate-500">Faces auto-blurred locally</p>
        </div>
      </div>

      <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6">
        <h3 className="text-base font-extrabold text-slate-900">What to Check Today</h3>
        <ul className="mt-3 space-y-2">
          {report.recommendations.map((rec, i) => (
            <li
              key={i}
              className="flex items-start gap-2.5 rounded-xl border border-indigo-100 bg-indigo-50/60 px-4 py-3 text-sm font-semibold text-slate-800"
            >
              <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full bg-indigo-600" />
              {rec}
            </li>
          ))}
        </ul>
      </div>

      {/* Money-Leakage Score & Ask Your Shop Copilot */}
      <div className="grid gap-6 lg:grid-cols-2">
        {leakage && (
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Morning Money-Leakage Score
                </p>
                <p className="mt-1 text-4xl font-extrabold text-rose-600">
                  {leakage.leakage_score}
                  <span className="text-base font-semibold text-slate-400"> / 100</span>
                </p>
              </div>
              <div className="rounded-2xl bg-rose-50 px-4 py-2 text-right">
                <p className="text-[11px] font-bold uppercase text-rose-500">Est. at Risk</p>
                <p className="text-lg font-extrabold text-rose-700">₹{leakage.total_rupees_at_risk}</p>
              </div>
            </div>

            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Top Leakage Causes</p>
              {leakage.top_causes.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">No leakage events recorded in the last 24h.</p>
              ) : (
                <ul className="mt-2 space-y-2">
                  {leakage.top_causes.map((c, idx) => (
                    <li
                      key={idx}
                      className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-700"
                    >
                      <span>
                        {c.cause} ({c.count}x)
                      </span>
                      <span className="font-extrabold text-rose-600">₹{c.rupees}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-6 space-y-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-indigo-600">
              Phase D · Ask Your Shop Copilot
            </p>
            <h3 className="mt-1 text-base font-extrabold text-slate-900">
              Ask anything about today&rsquo;s events
            </h3>
          </div>

          <form onSubmit={handleAsk} className="flex gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. What happened at the queue?"
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={asking}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-bold text-white shadow-sm"
            >
              {asking ? "Asking..." : "Ask"}
            </button>
          </form>

          {copilotRes && (
            <div className="space-y-2 rounded-2xl border border-indigo-100 bg-indigo-50/50 p-3.5 text-xs">
              <p className="font-bold text-slate-900">{copilotRes.answer}</p>
              <p className="text-[11px] text-slate-400">
                Source: {copilotRes.source} · {copilotRes.matched_events.length} matching clip(s)
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
