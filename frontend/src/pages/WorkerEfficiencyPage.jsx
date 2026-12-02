import React, { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "../api.js";

const VERTICALS = ["restaurant", "retail", "industrial", "services", "farming"];

const VERTICAL_META = {
  restaurant: { icon: "🍽️", label: "Restaurant", grad: "from-orange-500 via-amber-500 to-yellow-500", bg: "bg-amber-50", border: "border-amber-200", badge: "bg-amber-100 text-amber-800" },
  retail:     { icon: "🛒", label: "Retail",     grad: "from-pink-500 via-rose-500 to-orange-500",   bg: "bg-pink-50",  border: "border-pink-200",  badge: "bg-pink-100 text-pink-800" },
  industrial: { icon: "🏭", label: "Industrial", grad: "from-slate-600 via-zinc-700 to-gray-800",    bg: "bg-slate-50", border: "border-slate-200", badge: "bg-slate-100 text-slate-800" },
  services:   { icon: "🏥", label: "Services",   grad: "from-cyan-500 via-blue-500 to-indigo-600",   bg: "bg-cyan-50",  border: "border-cyan-200",  badge: "bg-cyan-100 text-cyan-800" },
  farming:    { icon: "🌾", label: "Farming",    grad: "from-green-500 via-emerald-500 to-teal-600", bg: "bg-green-50", border: "border-green-200", badge: "bg-green-100 text-green-800" },
};

const PROMPT_PRESETS = {
  restaurant: [
    "Alert me when a customer is at a table for >5 minutes without a waiter",
    "Are any chefs preparing fewer than 10 dishes per hour?",
    "Check waiter dish delivery efficiency and table wait times",
  ],
  retail: [
    "Alert if any cashier is idle for >15 minutes during peak hours",
    "Check if checkout queue has more than 5 customers waiting",
    "Which shelf zones have been empty without restocking?",
  ],
  industrial: [
    "Alert immediately if any worker is on the shop floor without PPE / hardhat",
    "Check production line output and defect rates",
    "Are any workers idle >20% of their shift?",
  ],
  services: [
    "Alert if any visitor at reception is unattended for >5 minutes",
    "Check if any campus zone has not been patrolled in 30 minutes",
    "Monitor patient wait times in OPD and triage areas",
  ],
  farming: [
    "Alert if any sprayer worker is operating without mask or gloves PPE",
    "Are any harvest workers idle in the field?",
    "Check irrigation coverage and equipment idle time",
  ],
};

function ScoreRing({ score }) {
  const color =
    score >= 85 ? "text-emerald-600 border-emerald-400 bg-emerald-50" :
    score >= 70 ? "text-amber-600 border-amber-400 bg-amber-50" :
                  "text-rose-600 border-rose-400 bg-rose-50";
  return (
    <div className={`flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl border-2 font-black shadow-inner ${color}`}>
      <span className="text-xl leading-none">{score}</span>
      <span className="text-[9px] uppercase tracking-wider opacity-75">/ 100</span>
    </div>
  );
}

export default function WorkerEfficiencyPage() {
  const [selectedVertical, setSelectedVertical] = useState("restaurant");
  const [workerCount, setWorkerCount] = useState(10);
  const [shift, setShift] = useState("morning");
  const [customPrompt, setCustomPrompt] = useState(PROMPT_PRESETS.restaurant[0]);
  const [alertTarget, setAlertTarget] = useState("manager");

  const { data: dashData, refetch: refetchDash } = useQuery({
    queryKey: ["efficiency-dashboard", workerCount],
    queryFn: () => api.efficiencyDashboard(workerCount),
  });

  const { data: shiftData, isLoading: shiftLoading, refetch: refetchShift } = useQuery({
    queryKey: ["efficiency-shift", selectedVertical, workerCount, shift],
    queryFn: () => api.efficiencyShiftReport(selectedVertical, { n_workers: workerCount, shift }),
  });

  const evalPromptMut = useMutation({
    mutationFn: (prompt) => api.efficiencyEvaluatePrompt(selectedVertical, { prompt }),
  });

  const addPromptMut = useMutation({
    mutationFn: (payload) => api.efficiencyAddPrompt(payload),
    onSuccess: () => refetchDash(),
  });

  const removePromptMut = useMutation({
    mutationFn: (id) => api.efficiencyRemovePrompt(id),
    onSuccess: () => refetchDash(),
  });

  const { data: ownerNotesData, refetch: refetchNotes } = useQuery({
    queryKey: ["owner-watch-notes", selectedVertical],
    queryFn: () => api.ownerWatchNotes(selectedVertical),
  });

  const ownerAnalyzeMut = useMutation({
    mutationFn: (prompt) =>
      api.ownerWatchAnalyze({
        vertical: selectedVertical,
        owner_prompt: prompt,
        n_frames: 3,
        labor_present: workerCount,
        actions_observed: [
          selectedVertical === "restaurant" ? "table_unattended_5min" :
          selectedVertical === "retail" ? "concealment_or_queue_surge" :
          selectedVertical === "industrial" ? "hardhat_missing_in_zone" :
          selectedVertical === "services" ? "visitor_unattended" :
          "sprayer_ppe_missing",
        ],
        detections_per_frame: [
          [{ label: "person", confidence: 0.91, bbox: [0.2, 0.2, 0.4, 0.7] }],
          [{ label: "person", confidence: 0.92, bbox: [0.21, 0.2, 0.41, 0.7] }],
          [{ label: "person", confidence: 0.9, bbox: [0.22, 0.2, 0.42, 0.7] }],
        ],
      }),
    onSuccess: () => refetchNotes(),
  });

  const ownerAckMut = useMutation({
    mutationFn: (noteId) => api.ownerWatchAck(noteId),
    onSuccess: () => refetchNotes(),
  });

  const handleVerticalChange = (v) => {
    setSelectedVertical(v);
    setCustomPrompt(PROMPT_PRESETS[v]?.[0] || "");
    evalPromptMut.reset();
  };

  const meta = VERTICAL_META[selectedVertical];
  const summary = dashData?.summary || {};
  const hc = shiftData?.headcount || {};

  return (
    <div className="min-h-screen space-y-6 pb-12">
      {/* ── HERO BANNER ── */}
      <div className={`relative overflow-hidden rounded-3xl bg-gradient-to-r ${meta.grad} p-6 text-white shadow-2xl md:p-8`}>
        <div className="absolute -right-8 -top-8 text-[10rem] opacity-10 select-none">{meta.icon}</div>
        <div className="relative flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="mb-2 inline-flex items-center gap-2 rounded-full bg-white/20 px-3 py-1 text-xs font-bold backdrop-blur">
              👷 Workforce &amp; Prompt Intelligence
            </div>
            <h1 className="text-3xl font-black tracking-tight md:text-4xl">
              Worker Efficiency &amp; Live Prompt Monitor
            </h1>
            <p className="mt-2 max-w-2xl text-sm opacity-90 md:text-base">
              Real-time labor headcount, per-worker output efficiency (dishes served, units produced, patrols),
              and custom manager prompts that immediately alert on bottlenecks.
            </p>
          </div>
          <div className="flex shrink-0 gap-3">
            <div className="rounded-2xl bg-white/15 p-4 text-center backdrop-blur">
              <p className="text-3xl font-black">{summary.avg_efficiency ?? "—"}</p>
              <p className="text-[11px] font-bold opacity-80">Avg Efficiency</p>
            </div>
            <div className="rounded-2xl bg-white/15 p-4 text-center backdrop-blur">
              <p className="text-3xl font-black">{summary.total_critical ?? 0}</p>
              <p className="text-[11px] font-bold opacity-80">Critical Alerts</p>
            </div>
          </div>
        </div>

        {/* Vertical Selector Pills */}
        <div className="relative mt-6 flex flex-wrap gap-2">
          {VERTICALS.map((v) => {
            const vm = VERTICAL_META[v];
            const active = selectedVertical === v;
            return (
              <button
                key={v}
                onClick={() => handleVerticalChange(v)}
                className={`rounded-xl px-4 py-2 text-xs font-extrabold transition-all ${
                  active
                    ? "bg-white text-slate-900 shadow-lg scale-105"
                    : "bg-white/20 text-white hover:bg-white/30 backdrop-blur"
                }`}
              >
                {vm.icon} {vm.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* ── HEADCOUNT & SHIFT CONTROLS ── */}
      <div className="grid gap-4 md:grid-cols-6">
        <div className="md:col-span-2 rounded-2xl border border-white/70 bg-white/85 p-4 shadow-sm backdrop-blur">
          <p className="mb-2 text-xs font-black uppercase tracking-wider text-slate-400">Shift Controls</p>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] font-bold text-slate-600">Registered Staff</label>
              <input
                type="number"
                min={2}
                max={50}
                value={workerCount}
                onChange={(e) => setWorkerCount(Math.max(2, Number(e.target.value) || 2))}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-1.5 text-sm font-bold"
              />
            </div>
            <div>
              <label className="text-[11px] font-bold text-slate-600">Shift</label>
              <select
                value={shift}
                onChange={(e) => setShift(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-1.5 text-sm font-bold"
              >
                <option value="morning">Morning</option>
                <option value="afternoon">Afternoon</option>
                <option value="night">Night</option>
              </select>
            </div>
          </div>
          <button
            onClick={() => refetchShift()}
            className="mt-3 w-full rounded-xl bg-indigo-600 py-2 text-xs font-bold text-white hover:bg-indigo-700 transition"
          >
            🔄 Refresh Live Snapshot
          </button>
          <button
            onClick={() =>
              api.downloadBlob(
                `/efficiency/shift/${selectedVertical}/export-csv?n_workers=${workerCount}&shift=${shift}`,
                `camtrack_${selectedVertical}_${shift}_efficiency.csv`
              )
            }
            className="mt-2 w-full rounded-xl border border-indigo-200 bg-indigo-50 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100 transition"
          >
            📥 Export Shift CSV
          </button>
        </div>

        {/* Headcount Breakdown */}
        {[
          { label: "Present",  val: hc.present  ?? "—", sub: `${hc.coverage_pct ?? 0}% coverage`, cls: "text-emerald-700 bg-emerald-50 border-emerald-200" },
          { label: "Active",   val: hc.active   ?? "—", sub: "Working on floor",                 cls: "text-indigo-700 bg-indigo-50 border-indigo-200" },
          { label: "Idle",     val: hc.idle     ?? "—", sub: "Needs reassignment",               cls: "text-amber-700 bg-amber-50 border-amber-200" },
          { label: "Absent",   val: hc.absent   ?? "—", sub: `On break: ${hc.on_break ?? 0}`,    cls: "text-rose-700 bg-rose-50 border-rose-200" },
        ].map((c, idx) => (
          <div key={idx} className={`flex flex-col justify-center rounded-2xl border p-4 text-center shadow-sm ${c.cls}`}>
            <p className="text-3xl font-black">{c.val}</p>
            <p className="text-xs font-extrabold uppercase tracking-wider">{c.label}</p>
            <p className="mt-1 text-[11px] opacity-75">{c.sub}</p>
          </div>
        ))}
      </div>

      {/* ── PROMPT-BASED REAL-TIME MONITOR ── */}
      <div className="rounded-3xl border border-indigo-200/80 bg-white/90 p-6 shadow-lg backdrop-blur">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-black text-slate-900">
              🎯 Manager Prompt Monitor ({meta.icon} {meta.label})
            </h2>
            <p className="text-xs text-slate-500">
              Tell the AI exactly what to watch for in plain language. It evaluates live workforce state and notifies the manager immediately.
            </p>
          </div>
          <span className="rounded-full bg-indigo-100 px-3 py-1 text-xs font-bold text-indigo-700">
            {(dashData?.prompt_monitors || []).length} Active Rules
          </span>
        </div>

        {/* Preset Chips */}
        <div className="mb-3 flex flex-wrap gap-2">
          {(PROMPT_PRESETS[selectedVertical] || []).map((preset, i) => (
            <button
              key={i}
              onClick={() => setCustomPrompt(preset)}
              className="rounded-full border border-indigo-100 bg-indigo-50/70 px-3 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 transition"
            >
              ✨ {preset}
            </button>
          ))}
        </div>

        {/* Input & Actions */}
        <div className="flex flex-col gap-3 md:flex-row">
          <input
            value={customPrompt}
            onChange={(e) => setCustomPrompt(e.target.value)}
            placeholder="e.g., Alert me if any table waits >5 min without a waiter..."
            className="flex-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
          />
          <select
            value={alertTarget}
            onChange={(e) => setAlertTarget(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs font-bold text-slate-700"
          >
            <option value="manager">Notify: Manager</option>
            <option value="owner">Notify: Owner</option>
            <option value="supervisor">Notify: Supervisor</option>
          </select>
          <button
            onClick={() => evalPromptMut.mutate(customPrompt)}
            disabled={!customPrompt.trim() || evalPromptMut.isPending}
            className="rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-xs font-extrabold text-white shadow hover:opacity-90 disabled:opacity-50"
          >
            {evalPromptMut.isPending ? "Evaluating..." : "⚡ Check Now"}
          </button>
          <button
            onClick={() => addPromptMut.mutate({ vertical: selectedVertical, prompt: customPrompt, alert_to: alertTarget })}
            disabled={!customPrompt.trim() || addPromptMut.isPending}
            className="rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-extrabold text-white shadow hover:bg-emerald-700 disabled:opacity-50"
          >
            ➕ Save 24/7 Rule
          </button>
        </div>

        {/* Evaluation Result */}
        {evalPromptMut.data && (
          <div className={`mt-4 rounded-2xl border p-4 ${
            evalPromptMut.data.alert_level === "critical" ? "border-red-200 bg-red-50" :
            evalPromptMut.data.alert_level === "high"     ? "border-amber-200 bg-amber-50" :
                                                            "border-emerald-200 bg-emerald-50"
          }`}>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-black uppercase tracking-wider text-slate-700">
                Live Prompt Result · Alert Level: {evalPromptMut.data.alert_level?.toUpperCase()}
              </span>
              <span className="text-xs font-bold text-slate-500">
                Confidence: {(evalPromptMut.data.confidence * 100).toFixed(0)}%
              </span>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <p className="mb-1 text-[11px] font-black uppercase text-slate-500">Findings</p>
                <ul className="space-y-1 text-xs font-semibold text-slate-800">
                  {(evalPromptMut.data.findings || []).map((f, i) => <li key={i}>{f}</li>)}
                </ul>
              </div>
              <div>
                <p className="mb-1 text-[11px] font-black uppercase text-slate-500">Recommended Manager Actions</p>
                <ul className="space-y-1 text-xs font-semibold text-indigo-800">
                  {(evalPromptMut.data.actions || []).map((a, i) => <li key={i}>→ {a}</li>)}
                </ul>
              </div>
            </div>
          </div>
        )}

        {/* Saved Rules */}
        {(dashData?.prompt_monitors || []).length > 0 && (
          <div className="mt-4 space-y-2">
            <p className="text-xs font-black uppercase tracking-wider text-slate-400">Active 24/7 Watch Rules</p>
            <div className="grid gap-2 md:grid-cols-2">
              {(dashData?.prompt_monitors || []).map((pm) => (
                <div key={pm.id} className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                  <div>
                    <span className="mr-2 rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-indigo-700">
                      {pm.vertical}
                    </span>
                    <span className="text-xs font-semibold text-slate-700">{pm.prompt}</span>
                  </div>
                  <button
                    onClick={() => removePromptMut.mutate(pm.id)}
                    className="ml-2 rounded-lg px-2 py-1 text-xs font-bold text-rose-600 hover:bg-rose-100"
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* ── TEAM KPI SUMMARY & RECOMMENDATIONS ── */}
      {shiftData && !shiftLoading && (
        <>
          <div className="grid gap-4 md:grid-cols-3">
            {/* Team Score */}
            <div className="flex items-center gap-4 rounded-2xl border border-white/70 bg-white/85 p-5 shadow-sm backdrop-blur">
              <ScoreRing score={shiftData.team_efficiency_score} />
              <div>
                <p className="text-xs font-black uppercase tracking-wider text-slate-400">Team Efficiency</p>
                <p className="text-lg font-black text-slate-900">{shiftData.team_grade}</p>
                <p className="text-xs text-slate-500">{shiftData.total_alerts} alert(s) triggered</p>
              </div>
            </div>

            {/* Top & Low Performers */}
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-5 shadow-sm">
              <p className="text-xs font-black uppercase tracking-wider text-emerald-700">🏆 Top Performer</p>
              {shiftData.top_performer && (
                <div className="mt-1 flex items-center justify-between">
                  <div>
                    <p className="text-base font-black text-slate-900">{shiftData.top_performer.worker_id}</p>
                    <p className="text-xs capitalize text-slate-600">{shiftData.top_performer.role.replace(/_/g, " ")}</p>
                  </div>
                  <span className="text-2xl font-black text-emerald-700">{shiftData.top_performer.efficiency_score}</span>
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-5 shadow-sm">
              <p className="text-xs font-black uppercase tracking-wider text-amber-700">📌 Needs Coaching</p>
              {shiftData.low_performer && (
                <div className="mt-1 flex items-center justify-between">
                  <div>
                    <p className="text-base font-black text-slate-900">{shiftData.low_performer.worker_id}</p>
                    <p className="text-xs capitalize text-slate-600">{shiftData.low_performer.role.replace(/_/g, " ")}</p>
                  </div>
                  <span className="text-2xl font-black text-amber-700">{shiftData.low_performer.efficiency_score}</span>
                </div>
              )}
            </div>
          </div>

          {/* Recommendations */}
          <div className="rounded-2xl border border-indigo-100 bg-indigo-50/80 p-4">
            <p className="mb-2 text-xs font-black uppercase tracking-wider text-indigo-700">AI Manager Recommendations</p>
            <div className="flex flex-wrap gap-2">
              {(shiftData.recommendations || []).map((rec, i) => (
                <span key={i} className="rounded-xl bg-white px-3 py-1.5 text-xs font-bold text-slate-700 shadow-sm">
                  {rec}
                </span>
              ))}
            </div>
          </div>

          {/* Per-Worker Breakdown Grid */}
          <div>
            <h3 className="mb-3 text-base font-black text-slate-800">
              👥 Individual Worker Efficiency ({(shiftData.workers || []).length} Present)
            </h3>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {(shiftData.workers || []).map((w) => (
                <div key={w.worker_id} className="rounded-2xl border border-white/70 bg-white/85 p-4 shadow-sm backdrop-blur">
                  <div className="mb-3 flex items-center justify-between">
                    <div>
                      <p className="text-base font-black text-slate-900">{w.worker_id}</p>
                      <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-bold capitalize ${meta.badge}`}>
                        {w.role.replace(/_/g, " ")}
                      </span>
                    </div>
                    <ScoreRing score={w.efficiency_score} />
                  </div>

                  <div className="space-y-1.5">
                    {Object.entries(w.metrics || {}).slice(0, 4).map(([k, v]) => (
                      <div key={k} className="flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1 text-xs">
                        <span className="capitalize text-slate-600">{k.replace(/_/g, " ")}</span>
                        <span className="font-bold text-slate-900">{v}</span>
                      </div>
                    ))}
                  </div>

                  {(w.alerts || []).length > 0 && (
                    <div className="mt-3 space-y-1">
                      {w.alerts.slice(0, 2).map((a, idx) => (
                        <p key={idx} className="rounded-lg bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700">
                          ⚠️ {a.message}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </>
      )}

      {/* ── OWNER ACTIVITY LOG & PROMPT VERIFICATION ── */}
      <div className="rounded-3xl border border-indigo-200/80 bg-white/90 p-6 shadow-lg backdrop-blur">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-black text-slate-900">
              📋 Business Owner Prompt Activity Log ({meta.icon} {meta.label})
            </h2>
            <p className="text-xs text-slate-500">
              Verifies that activities matching the owner&apos;s prompt are noted in real time and formatted into an Owner Report + WhatsApp alert.
            </p>
          </div>
          <button
            onClick={() => ownerAnalyzeMut.mutate(customPrompt)}
            disabled={!customPrompt.trim() || ownerAnalyzeMut.isPending}
            className="rounded-xl bg-gradient-to-r from-rose-600 to-orange-500 px-4 py-2 text-xs font-extrabold text-white shadow hover:opacity-90 disabled:opacity-50"
          >
            {ownerAnalyzeMut.isPending ? "Analyzing Clip..." : "🎥 Run Live Sample & Log to Owner"}
          </button>
        </div>

        {ownerAnalyzeMut.data?.owner_report && (
          <div className="mb-4 rounded-2xl border border-emerald-200 bg-emerald-50/80 p-4">
            <p className="text-xs font-black uppercase tracking-wider text-emerald-800">
              ✅ {ownerAnalyzeMut.data.owner_report.header} · Notified Owner: {ownerAnalyzeMut.data.owner_report.notified_owner ? "YES" : "NO"}
            </p>
            <p className="mt-1 text-xs font-semibold text-slate-700">
              {ownerAnalyzeMut.data.owner_report.whatsapp_message}
            </p>
          </div>
        )}

        <div className="space-y-2">
          {(ownerNotesData?.notes || []).slice(0, 8).map((n) => (
            <div key={n.note_id} className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-black uppercase ${
                    n.severity === "critical" ? "bg-red-100 text-red-700" :
                    n.severity === "high" ? "bg-amber-100 text-amber-700" : "bg-indigo-100 text-indigo-700"
                  }`}>
                    {n.severity}
                  </span>
                  <span className="text-xs font-extrabold text-slate-800">{n.owner_prompt}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">
                  Labor Present: <strong>{n.labor_present}</strong> · Efficiency: <strong>{n.team_efficiency_score}/100</strong> · Triggers: {(n.matched_triggers || []).map((t) => t.tag).join(", ")}
                </p>
              </div>
              {!n.acknowledged ? (
                <button
                  onClick={() => ownerAckMut.mutate(n.note_id)}
                  className="rounded-xl bg-indigo-600 px-3 py-1.5 text-[11px] font-bold text-white hover:bg-indigo-700"
                >
                  ✓ Acknowledge
                </button>
              ) : (
                <span className="rounded-xl bg-emerald-100 px-3 py-1 text-[11px] font-bold text-emerald-700">
                  ✓ Acknowledged
                </span>
              )}
            </div>
          ))}
          {(ownerNotesData?.notes || []).length === 0 && (
            <p className="text-xs text-slate-400">No activities noted yet for this vertical. Click &ldquo;Run Live Sample &amp; Log to Owner&rdquo; to test.</p>
          )}
        </div>
      </div>
    </div>
  );
}
