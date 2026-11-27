import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

export default function IndustrialCockpitPage() {
  const [msg, setMsg] = useState("");
  const [lang, setLang] = useState("en");

  const { data: cockpit, refetch } = useQuery({
    queryKey: ["industrial-cockpit", lang],
    queryFn: () => api.industrialCommandCenter(lang),
  });
  const { data: audit, refetch: refetchAudit } = useQuery({
    queryKey: ["industrial-audit"],
    queryFn: api.industrialSafetyAudit,
  });

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="glass-panel card-3d overflow-hidden rounded-3xl border border-cyan-200/70 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-cyan-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-cyan-700">
              Business 3 · Factory &amp; Warehouse AI
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">Factory &amp; Warehouse Cockpit</h2>
            <p className="text-sm text-slate-500">
              PPE compliance, machine idle downtime, forklift near-miss, dock detention &amp; fire-exit safety.
            </p>
            <select
              value={lang}
              onChange={(e) => setLang(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
            >
              <option value="en">English Summary</option>
              <option value="ta">தமிழ் (Tamil)</option>
              <option value="hi">हिन्दी (Hindi)</option>
            </select>
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-2xl border border-cyan-100 shadow-lg">
              <img
                src="/images/industrial-3d.jpg"
                alt="3D Factory & Loading Dock AI Twin"
                className="aspect-video w-full object-cover transition duration-700 hover:scale-105"
              />
            </div>
          </div>
        </div>
      </div>

      {msg && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-bold text-indigo-800">
          {msg}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-emerald-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-emerald-400 to-teal-500" />
          <p className="text-xs font-bold text-slate-500">Safety Audit Score</p>
          <p className="mt-1 text-3xl font-extrabold text-emerald-600">{audit?.safety_audit_score ?? 100}%</p>
          <p className="mt-1 text-xs text-slate-500">Verdict: {audit?.verdict || "PASS"}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-rose-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-rose-400 to-pink-500" />
          <p className="text-xs font-bold text-slate-500">PPE &amp; Fire-Exit Alerts</p>
          <p className="mt-1 text-3xl font-extrabold text-rose-600">
            {(cockpit?.ppe_violations ?? 0) + (cockpit?.fire_exit_blocked ?? 0)}
          </p>
          <p className="mt-1 text-xs text-slate-500">Near-misses: {cockpit?.forklift_near_misses ?? 0}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-amber-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-amber-400 to-orange-500" />
          <p className="text-xs font-bold text-slate-500">Idle Machine Cost</p>
          <p className="mt-1 text-3xl font-extrabold text-amber-600">₹{cockpit?.idle_downtime_rupees ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Dock breaches: {cockpit?.dock_detention_breaches ?? 0}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-cyan-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-cyan-400 to-blue-500" />
          <p className="text-xs font-bold text-slate-500">Cameras Online</p>
          <p className="mt-1 text-3xl font-extrabold text-indigo-700">
            {cockpit?.cameras_online ?? 0}/{cockpit?.cameras_total ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">24x7 perimeter &amp; bay monitoring</p>
        </div>
      </div>

      <MarqueeTicker
        tone="cyan"
        items={[
          "ISO 45001 PPE & HARDHAT COMPLIANCE",
          "FORKLIFT NEAR-MISS & CRANE ZONE",
          "MACHINE OEE & CONVEYOR JAM WATCH",
          "DOCK DETENTION & WEIGHBRIDGE LOGS",
          "CONFINED SPACE & LONE WORKER GUARD",
        ]}
      />

      {/* Upright Command Twin */}
      <div className="iso-stage">
        <div className="iso-board rounded-3xl border border-indigo-200/70 bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 p-6 text-white">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <span className="rounded-full bg-cyan-500/25 px-3 py-1 text-[10px] font-extrabold uppercase tracking-wider text-cyan-200">
                Live Plant Command Twin
              </span>
              <h3 className="mt-1.5 text-lg font-extrabold">Interactive Shop-Floor &amp; Loading-Dock Zones</h3>
            </div>
            <span className="text-xs font-semibold text-emerald-300">Click or hover zones</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-[11px] font-bold text-indigo-200">Assembly Line &amp; OEE</p>
              <p className="mt-1 text-lg font-extrabold">Active · 94%</p>
            </div>
            <div className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-[11px] font-bold text-amber-200">Forklift &amp; Crane Bay</p>
              <p className="mt-1 text-lg font-extrabold">{cockpit?.forklift_near_misses ?? 0} Near-Miss</p>
            </div>
            <div className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-[11px] font-bold text-emerald-200">Loading Dock &amp; Weighbridge</p>
              <p className="mt-1 text-lg font-extrabold">{cockpit?.dock_detention_breaches ?? 0} Breaches</p>
            </div>
            <div className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-[11px] font-bold text-rose-200">Fire Exit &amp; Hazmat</p>
              <p className="mt-1 text-lg font-extrabold">{cockpit?.fire_exit_blocked ?? 0} Blocked</p>
            </div>
          </div>
        </div>
      </div>

      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
        <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Industrial AI Floor Checks</h3>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={async () => {
              const r = await api.industrialPpeAudit();
              setMsg(`PPE Audit: ${r.ppe_compliance_pct}% (${r.violations_count} violation(s))`);
              refetch();
              refetchAudit();
            }}
            className="btn-3d rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white"
          >
            Run PPE Audit
          </button>
          <button
            onClick={async () => {
              const r = await api.industrialDowntime();
              setMsg(`Machine Downtime: ${r.idle_minutes}m idle (₹${r.estimated_downtime_rupees} est. loss)`);
              refetch();
            }}
            className="btn-3d rounded-xl bg-amber-600 px-4 py-2 text-xs font-bold text-white"
          >
            Check Machine Idle
          </button>
          <button
            onClick={async () => {
              const r = await api.industrialForklift();
              setMsg(`Forklift Safety: ${r.near_miss_detected ? `NEAR MISS (${r.pedestrians_at_risk} at risk)` : "Safe"}`);
              refetch();
              refetchAudit();
            }}
            className="btn-3d rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white"
          >
            Forklift Proximity
          </button>
          <button
            onClick={async () => {
              const r = await api.industrialDock();
              setMsg(`Dock Detention: ${r.detention_breaches} breach(es), ₹${r.detention_rupees} penalty`);
              refetch();
            }}
            className="btn-3d rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white"
          >
            Dock Detention
          </button>
          <button
            onClick={async () => {
              const r = await api.industrialFireExit();
              setMsg(`Fire Exit: ${r.fire_exit_blocked ? `BLOCKED (${r.obstruction_pct}%)` : "Clear"}`);
              refetch();
              refetchAudit();
            }}
            className="btn-3d rounded-xl bg-slate-800 px-4 py-2 text-xs font-bold text-white"
          >
            Fire-Exit Check
          </button>
        </div>
      </div>

      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
        <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">WhatsApp Plant Summary</h3>
        <pre className="whitespace-pre-wrap rounded-xl bg-slate-900 p-4 text-xs font-medium text-emerald-300">
          {cockpit?.whatsapp_summary || "Loading summary..."}
        </pre>
      </div>
    </div>
  );
}
