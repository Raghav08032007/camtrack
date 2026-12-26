import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import LanguageSelector from "../components/LanguageSelector.jsx";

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
    <div className="space-y-6">
      <div className="overflow-hidden rounded-card border border-cyan-200/70 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-cyan-50 px-3 py-1 text-xs font-bold text-cyan-700">
              Business 3 · Factory &amp; Warehouse AI
            </span>
            <h2 className="text-2xl font-bold text-slate-900 sm:text-3xl">Factory &amp; Warehouse Cockpit</h2>
            <p className="text-sm text-slate-600">
              PPE compliance, machine idle downtime, forklift near-miss, dock detention &amp; fire-exit safety.
            </p>
            <LanguageSelector value={lang} onChange={setLang} />
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-card border border-cyan-100 shadow-sm">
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
        <div className="rounded-card border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-bold text-indigo-800">
          {msg}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="cursor-pointer rounded-card border border-emerald-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-emerald-400" />
          <p className="text-xs font-bold text-slate-600">High-risk events</p>
          <p className="mt-1 text-3xl font-bold text-emerald-700">{audit ? audit.high_risk_events : "No data"}</p>
          <p className="mt-1 text-xs text-slate-600">
            {!audit ? "Loading…" : audit.events_checked === 0 ? "No events recorded yet" : `In the last ${audit.events_checked} events`}
          </p>
        </div>
        <div className="cursor-pointer rounded-card border border-rose-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-rose-400" />
          <p className="text-xs font-bold text-slate-600">PPE &amp; Fire-Exit Alerts</p>
          <p className="mt-1 text-3xl font-bold text-rose-700">
            {(cockpit?.ppe_violations ?? 0) + (cockpit?.fire_exit_blocked ?? 0)}
          </p>
          <p className="mt-1 text-xs text-slate-600">Near-misses: {cockpit?.forklift_near_misses ?? 0}</p>
        </div>
        <div className="cursor-pointer rounded-card border border-amber-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-amber-400" />
          <p className="text-xs font-bold text-slate-600">Idle Machine Cost</p>
          <p className="mt-1 text-3xl font-bold text-amber-700">{cockpit?.idle_downtime_rupees == null ? "Not costed" : `₹${cockpit.idle_downtime_rupees}`}</p>
          <p className="mt-1 text-xs text-slate-600">Dock breaches: {cockpit?.dock_detention_breaches ?? 0}</p>
        </div>
        <div className="cursor-pointer rounded-card border border-cyan-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-cyan-400" />
          <p className="text-xs font-bold text-slate-600">Cameras Online</p>
          <p className="mt-1 text-3xl font-bold text-indigo-700">
            {cockpit?.cameras_online ?? 0}/{cockpit?.cameras_total ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-600">From each box's last status report</p>
        </div>
      </div>


      {/* Upright Command Twin */}
      <div className="iso-stage">
        <div className="iso-board rounded-card border border-indigo-200/70 bg-slate-900 p-6 text-white">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <span className="rounded-full bg-cyan-500/25 px-3 py-1 text-xs font-bold text-cyan-200">
                Plant zones
              </span>
              <h3 className="mt-1.5 text-lg font-bold">Shop floor and loading dock</h3>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="iso-tile rounded-card border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-xs font-bold text-amber-200">Forklift &amp; Crane Bay</p>
              <p className="mt-1 text-lg font-bold">{cockpit?.forklift_near_misses ?? 0} Near-Miss</p>
            </div>
            <div className="iso-tile rounded-card border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-xs font-bold text-emerald-200">Loading Dock &amp; Weighbridge</p>
              <p className="mt-1 text-lg font-bold">{cockpit?.dock_detention_breaches ?? 0} Breaches</p>
            </div>
            <div className="iso-tile rounded-card border border-white/15 bg-white/10 p-3.5 backdrop-blur-md">
              <p className="text-xs font-bold text-rose-200">Fire Exit &amp; Hazmat</p>
              <p className="mt-1 text-lg font-bold">{cockpit?.fire_exit_blocked ?? 0} Blocked</p>
            </div>
          </div>
        </div>
      </div>

      <div className="rounded-card border border-amber-200 bg-amber-50/60 p-5 space-y-2">
        <h3 className="text-sm font-bold text-amber-800">Floor checks · Experimental</h3>
        <p className="text-xs text-amber-900">
          PPE, machine-idle, forklift, dock and fire-exit checks need a measured reading from a camera analyzer or an
          owner entry. They are not run from this page until the Industrial pack is wired to live analyzers.
          The counts above come only from events already recorded for your cameras.
        </p>
      </div>

      <div className="rounded-card border border-slate-200 p-5 space-y-2">
        <h3 className="text-sm font-bold text-slate-600">WhatsApp Plant Summary</h3>
        <pre className="whitespace-pre-wrap rounded-control bg-slate-900 p-4 text-xs font-medium text-emerald-300">
          {cockpit?.whatsapp_summary || "Loading summary..."}
        </pre>
      </div>
    </div>
  );
}
