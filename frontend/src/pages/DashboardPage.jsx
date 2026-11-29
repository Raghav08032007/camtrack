import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

const BUSINESS_VERTICALS = [
  {
    to: "/retail",
    badge: "Business 1 · Retail AI",
    title: "Retail Owner Cockpit",
    desc: "Money-leakage score, POS void guard, shelf restock & shoplifting alerts.",
    image: "/images/retail-3d.jpg",
    accent: "from-indigo-500 to-violet-600",
    border: "hover:border-indigo-400",
  },
  {
    to: "/restaurant",
    badge: "Business 2 · Kitchen AI",
    title: "Restaurant & Cloud Kitchen",
    desc: "Rider handover SLA, packing-station proof, FSSAI hygiene & waste alerts.",
    image: "/images/restaurant-3d.jpg",
    accent: "from-amber-500 to-rose-500",
    border: "hover:border-amber-400",
  },
  {
    to: "/industrial",
    badge: "Business 3 · Factory & Dock",
    title: "Factory & Warehouse Cockpit",
    desc: "PPE compliance, machine OEE downtime, forklift near-miss & dock SLA.",
    image: "/images/industrial-3d.jpg",
    accent: "from-cyan-500 to-blue-600",
    border: "hover:border-cyan-400",
  },
  {
    to: "/services",
    badge: "Business 4 · 6 Verticals",
    title: "Services, Campus & Mobility",
    desc: "Clinics, Schools, Societies, Petrol Pumps, Salons/Gyms & Hotels.",
    image: "/images/services-3d.jpg",
    accent: "from-violet-500 to-fuchsia-600",
    border: "hover:border-fuchsia-400",
  },
  {
    to: "/farming",
    badge: "Business 5 · Smart Farming",
    title: "Smart Farming & Agri-Ops",
    desc: "Wild-animal deterrence, dairy/livestock, cold-room & irrigation AI.",
    image: "/images/farming-3d.jpg",
    accent: "from-emerald-500 to-teal-600",
    border: "hover:border-emerald-400",
  },
];

export default function DashboardPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["dashboard"],
    queryFn: api.dashboard,
    refetchInterval: 10000,
  });

  if (isLoading) {
    return <div className="p-10 text-center text-slate-500">Loading dashboard...</div>;
  }

  const d = data || { events_today: 0, cameras_total: 0, cameras_online: 0, cameras_offline: 0, recent_events: [] };

  return (
    <div className="space-y-6">
      {/* Vibrant Animated Gradient Hero */}
      <div className="gradient-animate border-beam relative overflow-hidden rounded-3xl bg-gradient-to-r from-indigo-600 via-fuchsia-600 to-cyan-500 p-7 text-white shadow-2xl shadow-indigo-500/30">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <span className="inline-flex items-center gap-2 rounded-full bg-white/20 px-3.5 py-1 text-xs font-extrabold uppercase tracking-wider backdrop-blur">
              <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-300" />
              Live Edge Vision CRM
            </span>
            <h2 className="text-3xl font-extrabold leading-tight sm:text-4xl">
              Operations Command Center
            </h2>
            <p className="max-w-xl text-sm leading-relaxed text-indigo-50 sm:text-base">
              Real-time camera health, multi-vertical AI analytics, and instant alert evidence across every site.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <Link
                to="/cameras/new"
                className="btn-3d shimmer-btn rounded-xl bg-white px-5 py-2.5 text-sm font-extrabold text-indigo-700 shadow-lg"
              >
                + Add Camera
              </Link>
              <Link
                to="/retail"
                className="btn-3d rounded-xl border border-white/35 bg-white/15 px-5 py-2.5 text-sm font-bold text-white backdrop-blur hover:bg-white/25"
              >
                Open Retail Cockpit &rarr;
              </Link>
            </div>
          </div>
          <div className="lg:col-span-5">
            <div className="card-3d overflow-hidden rounded-2xl border border-white/30 bg-white/15 p-2 backdrop-blur-md shadow-2xl">
              <img
                src="/images/hero-vision.jpg"
                alt="CamTrack Vision Hub"
                className="aspect-video w-full rounded-xl object-cover transition duration-700 hover:scale-105"
              />
            </div>
          </div>
        </div>
      </div>

      {/* Colorful KPI Bento Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d cursor-pointer overflow-hidden rounded-2xl border border-indigo-200/80 p-5">
          <div className="mb-3 h-1.5 w-16 rounded-full bg-gradient-to-r from-indigo-500 to-violet-500" />
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Events Today</p>
          <p className="mt-2 text-4xl font-extrabold text-indigo-600">{d.events_today}</p>
          <p className="mt-1 text-xs font-semibold text-slate-400">Edge AI detections logged</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer overflow-hidden rounded-2xl border border-emerald-200/80 p-5">
          <div className="mb-3 h-1.5 w-16 rounded-full bg-gradient-to-r from-emerald-400 to-teal-500" />
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Cameras Online</p>
          <p className="mt-2 text-4xl font-extrabold text-emerald-600">{d.cameras_online}</p>
          <p className="mt-1 text-xs font-semibold text-slate-400">Active RTSP &amp; IP streams</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer overflow-hidden rounded-2xl border border-rose-200/80 p-5">
          <div className="mb-3 h-1.5 w-16 rounded-full bg-gradient-to-r from-rose-400 to-orange-500" />
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Cameras Offline</p>
          <p className="mt-2 text-4xl font-extrabold text-rose-600">{d.cameras_offline}</p>
          <p className="mt-1 text-xs font-semibold text-slate-400">Awaiting edge heartbeat</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer overflow-hidden rounded-2xl border border-cyan-200/80 p-5">
          <div className="mb-3 h-1.5 w-16 rounded-full bg-gradient-to-r from-cyan-400 to-blue-500" />
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Total Cameras</p>
          <p className="mt-2 text-4xl font-extrabold text-slate-900">{d.cameras_total}</p>
          <p className="mt-1 text-xs font-semibold text-slate-400">Provisioned across sites</p>
        </div>
      </div>

      {/* Moving Letters Marquee Under KPI Cards */}
      <MarqueeTicker
        tone="indigo"
        items={[
          "YOLOX-NANO ONNX EDGE READY",
          "RETAIL POS & SHRINKAGE GUARD",
          "FSSAI KITCHEN HYGIENE & PACKING PROOF",
          "FACTORY PPE & FORKLIFT NEAR-MISS AI",
          "CLINICS • SCHOOLS • SOCIETIES • PETROL • HOTELS",
          "ENGLISH / TAMIL / HINDI VOICE BRIEFS",
        ]}
      />

      {/* 4 Interactive Business Cockpits with 3D Images */}
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xl font-extrabold text-slate-900">Business AI Cockpits</h3>
            <p className="text-xs font-medium text-slate-500">
              Select a workspace below — every card responds with tactile motion &amp; live telemetry.
            </p>
          </div>
          <Link to="/tools" className="text-xs font-bold text-indigo-600 hover:underline">
            Explore Vision Tools &rarr;
          </Link>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
          {BUSINESS_VERTICALS.map((v) => (
            <Link
              key={v.to}
              to={v.to}
              className={`glass-panel card-3d group overflow-hidden rounded-2xl border border-slate-200/90 p-3.5 ${v.border}`}
            >
              <div className="relative overflow-hidden rounded-xl">
                <img
                  src={v.image}
                  alt={v.title}
                  className="aspect-video w-full object-cover transition duration-500 group-hover:scale-105"
                />
                <span
                  className={`absolute left-2.5 top-2.5 rounded-full bg-gradient-to-r ${v.accent} px-2.5 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-white shadow`}
                >
                  {v.badge}
                </span>
              </div>
              <div className="mt-3 space-y-1 px-0.5">
                <h4 className="text-base font-extrabold text-slate-900 transition-colors group-hover:text-indigo-700">
                  {v.title}
                </h4>
                <p className="text-xs leading-relaxed text-slate-500">{v.desc}</p>
              </div>
            </Link>
          ))}
        </div>
      </div>

      {/* Recent Events Section */}
      <div className="glass-panel rounded-3xl border border-slate-200/90 p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-lg font-extrabold text-slate-900">Recent Events</h3>
            <p className="text-xs text-slate-500">Live snapshots and motion-triggered alerts from your edge boxes</p>
          </div>
          <Link to="/events" className="btn-3d rounded-xl bg-indigo-50 px-3.5 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100">
            View Full Timeline &rarr;
          </Link>
        </div>
        {d.recent_events.length === 0 ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-dashed border-indigo-200 bg-gradient-to-r from-indigo-50/70 via-white to-cyan-50/70 p-5">
            <div className="space-y-1">
              <p className="text-sm font-extrabold text-slate-800">Ready for Your Live Camera Feed</p>
              <p className="text-xs text-slate-500">
                Connect your Home RTSP Camera or Android IP Webcam in Sites &amp; Cameras and start the ONNX Edge Agent.
              </p>
            </div>
            <Link
              to="/sites"
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-extrabold text-white shadow-md"
            >
              Configure Camera &amp; Edge Key
            </Link>
          </div>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {d.recent_events.map((evt) => (
              <div key={evt.id} className="card-3d rounded-2xl border border-slate-200 bg-white p-3.5">
                {evt.snapshot_url && (
                  <img
                    src={evt.snapshot_url}
                    alt={evt.type}
                    className="mb-2.5 aspect-video w-full rounded-xl bg-slate-900 object-cover"
                  />
                )}
                <div className="flex items-center justify-between text-xs">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-bold uppercase text-indigo-700">
                    {evt.type}
                  </span>
                  <span className="font-semibold text-slate-400">
                    {new Date(evt.occurred_at).toLocaleTimeString()}
                  </span>
                </div>
                <p className="mt-1.5 text-xs font-bold text-slate-700">{evt.camera_name}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
