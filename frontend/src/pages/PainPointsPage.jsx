import React, { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";

/* ─────────────────────────── helpers ─────────────────────────── */
const API = (path) =>
  fetch(`/api${path}`, {
    headers: { Authorization: `Bearer ${localStorage.getItem("ct_access_token") || ""}` },
  }).then((r) => r.json());

const VERTICAL_META = {
  retail:      { icon: "🛒", label: "Retail",      grad: "from-pink-500 via-rose-500 to-orange-500",   bg: "bg-pink-50",   border: "border-pink-200",   badge: "bg-pink-100 text-pink-700" },
  restaurant:  { icon: "🍽️", label: "Restaurant",  grad: "from-orange-400 via-amber-500 to-yellow-500", bg: "bg-amber-50",  border: "border-amber-200",  badge: "bg-amber-100 text-amber-700" },
  industrial:  { icon: "🏭", label: "Industrial",  grad: "from-slate-600 via-zinc-600 to-gray-700",    bg: "bg-slate-50",  border: "border-slate-200",  badge: "bg-slate-100 text-slate-700" },
  services:    { icon: "🏥", label: "Services",    grad: "from-cyan-500 via-blue-500 to-indigo-500",   bg: "bg-cyan-50",   border: "border-cyan-200",   badge: "bg-cyan-100 text-cyan-700" },
  farming:     { icon: "🌾", label: "Farming",     grad: "from-green-500 via-emerald-500 to-teal-600", bg: "bg-green-50",  border: "border-green-200",  badge: "bg-green-100 text-green-700" },
};

const SEV_META = {
  critical: { label: "Critical",  cls: "bg-red-100 text-red-700 border border-red-200",    dot: "bg-red-500",    ring: "ring-red-400" },
  high:     { label: "High",      cls: "bg-orange-100 text-orange-700 border border-orange-200", dot: "bg-orange-500", ring: "ring-orange-400" },
  medium:   { label: "Medium",    cls: "bg-yellow-100 text-yellow-700 border border-yellow-200", dot: "bg-yellow-500", ring: "ring-yellow-400" },
  low:      { label: "Low",       cls: "bg-green-100 text-green-700 border border-green-200",  dot: "bg-green-500",  ring: "ring-green-400" },
};

function fmt(n) {
  if (!n || n === 0) return "—";
  if (n >= 10000000) return `₹${(n / 10000000).toFixed(1)}Cr`;
  if (n >= 100000)   return `₹${(n / 100000).toFixed(1)}L`;
  if (n >= 1000)     return `₹${(n / 1000).toFixed(0)}K`;
  return `₹${n}`;
}

/* ─────────────────────────── STAT CARD ───────────────────────── */
function StatCard({ icon, label, value, sub, grad }) {
  return (
    <div className={`relative overflow-hidden rounded-2xl bg-gradient-to-br ${grad} p-5 text-white shadow-lg`}>
      <div className="absolute -right-4 -top-4 text-7xl opacity-10">{icon}</div>
      <p className="text-3xl font-black">{value}</p>
      <p className="mt-0.5 text-sm font-bold opacity-90">{label}</p>
      {sub && <p className="mt-1 text-xs opacity-70">{sub}</p>}
    </div>
  );
}

/* ─────────────────────────── PAIN POINT CARD ─────────────────── */
function PainCard({ pp, vertical, onClick, isSelected }) {
  const meta = VERTICAL_META[vertical] || VERTICAL_META.retail;
  const sev  = SEV_META[pp.severity] || SEV_META.medium;
  return (
    <button
      onClick={() => onClick(pp)}
      className={`group w-full text-left rounded-2xl border-2 transition-all duration-300 overflow-hidden
        ${isSelected
          ? `${meta.border} shadow-xl scale-[1.02] ring-2 ${sev.ring}`
          : "border-white/60 hover:border-indigo-200 hover:shadow-lg hover:scale-[1.01]"}
        bg-white/80 backdrop-blur shadow-sm`}
    >
      {/* Coloured top bar */}
      <div className={`h-1.5 w-full bg-gradient-to-r ${meta.grad}`} />

      <div className="p-4">
        {/* Header */}
        <div className="mb-3 flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-2xl">{meta.icon}</span>
            <span className={`rounded-full px-2 py-0.5 text-[10px] font-black uppercase tracking-widest ${sev.cls}`}>
              <span className={`mr-1 inline-block h-1.5 w-1.5 rounded-full ${sev.dot}`} />
              {sev.label}
            </span>
          </div>
          <span className="shrink-0 rounded-lg bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-500">
            #{pp.id}
          </span>
        </div>

        <h3 className="mb-1.5 text-sm font-extrabold leading-tight text-slate-800 group-hover:text-indigo-700 transition-colors">
          {pp.title}
        </h3>
        <p className="mb-3 line-clamp-2 text-xs text-slate-500 leading-relaxed">{pp.description}</p>

        {/* Metrics */}
        <div className="grid grid-cols-2 gap-2">
          {pp.avg_loss_inr_per_month > 0 && (
            <div className="rounded-xl bg-red-50 p-2 text-center">
              <p className="text-[9px] font-bold uppercase text-red-400">Monthly Loss</p>
              <p className="text-sm font-black text-red-700">{fmt(pp.avg_loss_inr_per_month)}</p>
            </div>
          )}
          {pp.roi?.annual_saving_inr > 0 && (
            <div className="rounded-xl bg-green-50 p-2 text-center">
              <p className="text-[9px] font-bold uppercase text-green-400">Annual Saving</p>
              <p className="text-sm font-black text-green-700">{fmt(pp.roi.annual_saving_inr)}</p>
            </div>
          )}
          {pp.roi?.payback_months && (
            <div className="rounded-xl bg-indigo-50 p-2 text-center">
              <p className="text-[9px] font-bold uppercase text-indigo-400">Payback</p>
              <p className="text-sm font-black text-indigo-700">{pp.roi.payback_months} mo</p>
            </div>
          )}
          {pp.ai_solution?.alert_time_seconds && (
            <div className="rounded-xl bg-amber-50 p-2 text-center">
              <p className="text-[9px] font-bold uppercase text-amber-500">Alert In</p>
              <p className="text-sm font-black text-amber-700">{pp.ai_solution.alert_time_seconds}s</p>
            </div>
          )}
        </div>
      </div>
    </button>
  );
}

/* ─────────────────────────── DETAIL PANEL ────────────────────── */
function DetailPanel({ pp, vertical, onClose }) {
  const meta = VERTICAL_META[vertical] || VERTICAL_META.retail;
  const sev  = SEV_META[pp.severity] || SEV_META.medium;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm"
         onClick={onClose}>
      <div
        className="relative max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-3xl bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header gradient */}
        <div className={`bg-gradient-to-r ${meta.grad} p-6 text-white rounded-t-3xl`}>
          <div className="flex items-start justify-between">
            <div>
              <div className="mb-2 flex items-center gap-2">
                <span className="text-2xl">{meta.icon}</span>
                <span className="rounded-full bg-white/20 px-3 py-0.5 text-xs font-bold backdrop-blur">{meta.label}</span>
                <span className={`rounded-full px-3 py-0.5 text-xs font-black ${sev.cls}`}>{sev.label}</span>
              </div>
              <h2 className="text-xl font-black leading-tight">{pp.title}</h2>
              <p className="mt-1 text-sm opacity-80">#{pp.id} · Frequency: {pp.frequency}</p>
            </div>
            <button onClick={onClose}
              className="rounded-xl bg-white/20 p-2 text-white hover:bg-white/40 transition text-lg">✕</button>
          </div>
        </div>

        <div className="p-6 space-y-5">

          {/* Description */}
          <div>
            <h4 className="mb-1.5 text-xs font-black uppercase tracking-wider text-slate-400">The Problem</h4>
            <p className="rounded-2xl bg-red-50 p-4 text-sm text-slate-700 leading-relaxed border border-red-100">{pp.description}</p>
          </div>

          {/* Traditional approach */}
          <div>
            <h4 className="mb-1.5 text-xs font-black uppercase tracking-wider text-slate-400">Traditional Approach & Why It Fails</h4>
            <div className="rounded-2xl bg-slate-50 p-4 border border-slate-100">
              <p className="mb-2 text-sm font-semibold text-slate-700">Currently: {pp.traditional_approach}</p>
              <ul className="space-y-1">
                {(pp.traditional_drawbacks || []).map((d, i) => (
                  <li key={i} className="flex items-start gap-2 text-xs text-slate-600">
                    <span className="mt-0.5 text-red-500 font-bold">✗</span> {d}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* AI Solution */}
          <div>
            <h4 className="mb-1.5 text-xs font-black uppercase tracking-wider text-slate-400">CamTrack AI Solution</h4>
            <div className={`rounded-2xl ${meta.bg} p-4 border ${meta.border}`}>
              <p className="mb-2 text-base font-extrabold text-slate-800">🤖 {pp.ai_solution?.name}</p>
              <p className="mb-3 text-sm text-slate-700 leading-relaxed">{pp.ai_solution?.how}</p>
              <div className="flex flex-wrap gap-2">
                {(pp.ai_solution?.features || []).map((f, i) => (
                  <span key={i} className="flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 shadow-sm border border-slate-100">
                    <span className="text-green-500">✓</span> {f}
                  </span>
                ))}
              </div>
              {pp.ai_solution?.alert_time_seconds && (
                <div className="mt-3 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-black text-white">
                  ⚡ Alert in {pp.ai_solution.alert_time_seconds} seconds
                </div>
              )}
            </div>
          </div>

          {/* ROI */}
          {pp.roi && Object.keys(pp.roi).length > 0 && (
            <div>
              <h4 className="mb-1.5 text-xs font-black uppercase tracking-wider text-slate-400">Return on Investment</h4>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {pp.avg_loss_inr_per_month > 0 && (
                  <div className="rounded-2xl bg-red-50 p-3 text-center border border-red-100">
                    <p className="text-[9px] font-black uppercase text-red-400">Monthly Loss Identified</p>
                    <p className="text-lg font-black text-red-700">{fmt(pp.avg_loss_inr_per_month)}</p>
                  </div>
                )}
                {pp.roi?.annual_saving_inr > 0 && (
                  <div className="rounded-2xl bg-green-50 p-3 text-center border border-green-100">
                    <p className="text-[9px] font-black uppercase text-green-400">Annual Saving</p>
                    <p className="text-lg font-black text-green-700">{fmt(pp.roi.annual_saving_inr)}</p>
                  </div>
                )}
                {pp.roi?.payback_months && (
                  <div className="rounded-2xl bg-indigo-50 p-3 text-center border border-indigo-100">
                    <p className="text-[9px] font-black uppercase text-indigo-400">Payback Period</p>
                    <p className="text-lg font-black text-indigo-700">{pp.roi.payback_months} months</p>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Case Study */}
          {pp.case_study && (
            <div className="rounded-2xl bg-gradient-to-r from-indigo-50 to-purple-50 p-4 border border-indigo-100">
              <p className="mb-1 text-xs font-black uppercase tracking-wider text-indigo-400">📊 Real-World Impact</p>
              <p className="text-sm font-semibold text-slate-800">{pp.case_study}</p>
            </div>
          )}

          {/* Tags */}
          <div className="flex flex-wrap gap-2">
            {(pp.tags || []).map((t, i) => (
              <span key={i} className={`rounded-full px-3 py-1 text-xs font-bold ${meta.badge}`}>#{t}</span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ─────────────────────────── ROI CALCULATOR ──────────────────── */
function ROICalculator({ roiData }) {
  const VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"];
  const [selected, setSelected] = useState("retail");
  const roi = roiData?.[selected];

  return (
    <div className="rounded-3xl bg-gradient-to-br from-indigo-600 via-violet-700 to-purple-800 p-6 text-white shadow-2xl">
      <h3 className="mb-4 text-xl font-black">💰 ROI Calculator</h3>
      <div className="mb-4 flex flex-wrap gap-2">
        {VERTICALS.map((v) => (
          <button key={v}
            onClick={() => setSelected(v)}
            className={`rounded-xl px-3 py-1.5 text-xs font-bold transition ${
              selected === v ? "bg-white text-indigo-700" : "bg-white/15 hover:bg-white/25"
            }`}
          >
            {VERTICAL_META[v]?.icon} {VERTICAL_META[v]?.label}
          </button>
        ))}
      </div>

      {roi && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <ROIMetric label="Monthly Loss Found" value={fmt(roi.total_monthly_loss_identified_inr)} sub="across all pain points" />
          <ROIMetric label="Monthly Saving" value={fmt(roi.monthly_saving_inr)} sub={`${roi.recovery_rate_pct}% recovery rate`} />
          <ROIMetric label="Annual ROI" value={fmt(roi.annual_roi_inr)} sub="net of CamTrack cost" />
          <ROIMetric label="ROI Multiple" value={`${roi.roi_multiple}×`} sub={`Payback in ${roi.payback_days} days`} />
        </div>
      )}
    </div>
  );
}

function ROIMetric({ label, value, sub }) {
  return (
    <div className="rounded-2xl bg-white/15 p-3 text-center backdrop-blur">
      <p className="text-xl font-black">{value}</p>
      <p className="text-xs font-bold opacity-90">{label}</p>
      {sub && <p className="text-[10px] opacity-60">{sub}</p>}
    </div>
  );
}

/* ─────────────────────────── CROSS VERTICAL ──────────────────── */
function CrossVerticalCard({ pp }) {
  return (
    <div className="rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 to-purple-50 p-4 shadow">
      <div className="mb-2 flex items-center gap-2">
        <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-black uppercase text-indigo-600">#{pp.id}</span>
        <span className={`rounded-full px-2 py-0.5 text-[10px] font-black ${SEV_META[pp.severity]?.cls}`}>{pp.severity}</span>
      </div>
      <h4 className="mb-1.5 text-sm font-extrabold text-slate-800">{pp.title}</h4>
      <p className="mb-2 text-xs text-slate-600 leading-relaxed">{pp.description}</p>
      <p className="mb-2 text-xs font-semibold text-indigo-700">🤖 {pp.ai_solution}</p>
      {pp.avg_saving_inr_per_month > 0 && (
        <p className="text-xs font-bold text-green-700">Monthly saving: {fmt(pp.avg_saving_inr_per_month)}</p>
      )}
      <div className="mt-2 flex flex-wrap gap-1">
        {(pp.affected_verticals || []).map((v) => (
          <span key={v} className={`rounded-full px-2 py-0.5 text-[9px] font-bold ${VERTICAL_META[v]?.badge}`}>
            {VERTICAL_META[v]?.icon} {VERTICAL_META[v]?.label}
          </span>
        ))}
      </div>
    </div>
  );
}

/* ─────────────────────────── MAIN PAGE ───────────────────────── */
export default function PainPointsPage() {
  const [activeVertical, setActiveVertical] = useState("all");
  const [activeSeverity, setActiveSeverity] = useState("all");
  const [selectedPP, setSelectedPP] = useState(null);
  const [activeTab, setActiveTab] = useState("problems");
  const [searchText, setSearchText] = useState("");

  const { data: dashData } = useQuery({
    queryKey: ["pain-dashboard"],
    queryFn: () => API("/pain-points/dashboard"),
  });

  const { data: roiData } = useQuery({
    queryKey: ["pain-roi-all"],
    queryFn: () => API("/pain-points/roi/all"),
  });

  const { data: crossData } = useQuery({
    queryKey: ["pain-cross"],
    queryFn: () => API("/pain-points/cross-vertical"),
  });

  const stats = dashData?.summary || {};
  const perVertical = dashData?.per_vertical || {};

  // Build flat list for filtering
  const allPPs = Object.entries(perVertical).flatMap(([v, vd]) =>
    (vd.pain_points || []).map((pp) => ({ ...pp, vertical: v }))
  );

  const filtered = allPPs.filter((pp) => {
    if (activeVertical !== "all" && pp.vertical !== activeVertical) return false;
    if (activeSeverity !== "all" && pp.severity !== activeSeverity) return false;
    if (searchText && !pp.title.toLowerCase().includes(searchText.toLowerCase()) &&
        !pp.description.toLowerCase().includes(searchText.toLowerCase())) return false;
    return true;
  });

  const VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"];

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50/60 to-purple-50/80 p-4 md:p-6">

      {/* ── HERO ── */}
      <div className="mb-8 overflow-hidden rounded-3xl bg-gradient-to-r from-rose-600 via-orange-500 to-amber-500 p-6 text-white shadow-2xl md:p-8">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="mb-2 inline-flex items-center gap-2 rounded-full bg-white/20 px-3 py-1 text-xs font-bold backdrop-blur">
              🎯 Business Intelligence Engine
            </div>
            <h1 className="mb-2 text-3xl font-black tracking-tight md:text-4xl">
              Pain Points &amp; AI Solutions
            </h1>
            <p className="max-w-xl text-sm opacity-90 md:text-base">
              Every real-world business pain point, identified and solved with CamTrack AI.
              Stop losing money to problems that have solutions.
            </p>
          </div>
          <div className="shrink-0 rounded-2xl bg-white/15 p-4 text-center backdrop-blur">
            <p className="text-4xl font-black">{stats.total_pain_points || "—"}</p>
            <p className="text-xs font-bold opacity-80">Pain Points Solved</p>
            <p className="mt-1 text-xs opacity-60">{stats.critical_pain_points} critical identified</p>
          </div>
        </div>

        {/* Summary Stats */}
        <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
          {[
            { label: "Monthly Loss Identified", value: fmt(stats.total_monthly_loss_identified_inr), icon: "🔴" },
            { label: "Annual Saving Potential",  value: fmt(stats.total_annual_saving_potential_inr), icon: "🟢" },
            { label: "Avg Payback Period",        value: `${stats.avg_payback_months || 3} months`, icon: "⏱️" },
            { label: "Verticals Covered",         value: stats.verticals_covered || 5, icon: "🏢" },
          ].map((s, i) => (
            <div key={i} className="rounded-2xl bg-white/15 p-3 backdrop-blur">
              <p className="text-xs font-bold opacity-70">{s.icon} {s.label}</p>
              <p className="text-xl font-black">{s.value}</p>
            </div>
          ))}
        </div>
      </div>

      {/* ── VERTICAL STAT CARDS ── */}
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
        {VERTICALS.map((v) => {
          const vd = perVertical[v] || {};
          const meta = VERTICAL_META[v];
          return (
            <button key={v}
              onClick={() => setActiveVertical(activeVertical === v ? "all" : v)}
              className={`group rounded-2xl p-4 text-left shadow transition-all duration-200 ${
                activeVertical === v
                  ? `bg-gradient-to-br ${meta.grad} text-white scale-[1.03] shadow-lg`
                  : "bg-white/80 hover:scale-[1.02] hover:shadow-md backdrop-blur"
              }`}
            >
              <p className="text-2xl mb-1">{meta.icon}</p>
              <p className={`text-xs font-black uppercase tracking-wide ${activeVertical === v ? "text-white" : "text-slate-500"}`}>{meta.label}</p>
              <p className={`text-lg font-black ${activeVertical === v ? "text-white" : "text-slate-800"}`}>{vd.total || 0} issues</p>
              <p className={`text-[10px] font-semibold ${activeVertical === v ? "text-white/70" : "text-red-500"}`}>
                {vd.critical || 0} critical
              </p>
            </button>
          );
        })}
      </div>

      {/* ── TABS ── */}
      <div className="mb-5 flex flex-wrap gap-2">
        {[
          { id: "problems", label: "🩺 All Pain Points" },
          { id: "roi", label: "💰 ROI Calculator" },
          { id: "cross", label: "🔗 Cross-Business" },
        ].map((t) => (
          <button key={t.id} onClick={() => setActiveTab(t.id)}
            className={`rounded-xl px-4 py-2 text-sm font-bold transition ${
              activeTab === t.id
                ? "bg-indigo-600 text-white shadow"
                : "bg-white/80 text-slate-600 hover:bg-indigo-50 backdrop-blur"
            }`}>
            {t.label}
          </button>
        ))}
      </div>

      {/* ── PROBLEMS TAB ── */}
      {activeTab === "problems" && (
        <>
          {/* Filters */}
          <div className="mb-5 flex flex-wrap gap-3 items-center">
            <div className="relative flex-1 min-w-[200px]">
              <input
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="🔍 Search pain points..."
                className="w-full rounded-xl border border-slate-200 bg-white/80 backdrop-blur px-4 py-2.5 text-sm shadow-sm focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
            </div>
            <div className="flex gap-2 flex-wrap">
              {["all", "critical", "high", "medium"].map((s) => (
                <button key={s} onClick={() => setActiveSeverity(s)}
                  className={`rounded-xl px-3 py-2 text-xs font-bold transition capitalize ${
                    activeSeverity === s
                      ? s === "critical" ? "bg-red-600 text-white" : s === "high" ? "bg-orange-500 text-white" : s === "medium" ? "bg-yellow-500 text-white" : "bg-indigo-600 text-white"
                      : "bg-white/80 text-slate-600 hover:bg-slate-100 backdrop-blur border border-slate-200"
                  }`}>
                  {s === "all" ? "All Severities" : s}
                </button>
              ))}
            </div>
            <span className="text-sm text-slate-500 font-semibold">
              {filtered.length} pain points
            </span>
          </div>

          {/* Grid */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {filtered.map((pp) => (
              <PainCard
                key={pp.id}
                pp={pp}
                vertical={pp.vertical}
                onClick={setSelectedPP}
                isSelected={selectedPP?.id === pp.id}
              />
            ))}
          </div>

          {filtered.length === 0 && (
            <div className="mt-8 text-center text-slate-400">
              <p className="text-5xl mb-3">🔍</p>
              <p className="text-lg font-bold">No pain points match your filters</p>
              <button onClick={() => { setActiveVertical("all"); setActiveSeverity("all"); setSearchText(""); }}
                className="mt-3 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-bold text-white">
                Clear Filters
              </button>
            </div>
          )}
        </>
      )}

      {/* ── ROI TAB ── */}
      {activeTab === "roi" && roiData && (
        <div className="space-y-5">
          <ROICalculator roiData={roiData} />
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {VERTICALS.map((v) => {
              const roi = roiData[v] || {};
              const meta = VERTICAL_META[v];
              return (
                <div key={v} className={`rounded-2xl border ${meta.border} ${meta.bg} p-5 shadow`}>
                  <div className="mb-3 flex items-center gap-2">
                    <span className="text-2xl">{meta.icon}</span>
                    <h3 className="font-extrabold text-slate-800">{meta.label}</h3>
                  </div>
                  <div className="space-y-2 text-sm">
                    <Row label="Monthly Loss Found" value={fmt(roi.total_monthly_loss_identified_inr)} cls="text-red-700" />
                    <Row label="Monthly Saving"     value={fmt(roi.monthly_saving_inr)} cls="text-green-700" />
                    <Row label="Net Annual Benefit" value={fmt(roi.annual_roi_inr)} cls="text-indigo-700 font-black" />
                    <Row label="ROI Multiple"       value={`${roi.roi_multiple}×`} cls="text-purple-700 font-black" />
                    <Row label="Payback"            value={`${roi.payback_days} days`} cls="text-slate-700" />
                    <Row label="Pain Points"        value={`${roi.pain_points_count} (${roi.critical_count} critical)`} cls="text-slate-600" />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ── CROSS VERTICAL TAB ── */}
      {activeTab === "cross" && (
        <div>
          <div className="mb-4 rounded-2xl bg-indigo-600 p-4 text-white">
            <p className="text-sm font-bold opacity-80 mb-1">Common Pain Points Across All Verticals</p>
            <p className="text-xs opacity-70">These issues affect every type of business — CamTrack solves all of them from a single platform.</p>
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {(crossData?.pain_points || []).map((pp) => (
              <CrossVerticalCard key={pp.id} pp={pp} />
            ))}
          </div>
        </div>
      )}

      {/* ── DETAIL MODAL ── */}
      {selectedPP && (
        <DetailPanel pp={selectedPP} vertical={selectedPP.vertical} onClose={() => setSelectedPP(null)} />
      )}
    </div>
  );
}

function Row({ label, value, cls }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-slate-500 text-xs">{label}</span>
      <span className={`font-bold text-sm ${cls}`}>{value}</span>
    </div>
  );
}
