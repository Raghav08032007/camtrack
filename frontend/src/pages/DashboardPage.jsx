import ProtectedMedia from "../components/ProtectedMedia.jsx";
import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

export default function DashboardPage() {
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["dashboard"],
    queryFn: api.dashboard,
    refetchInterval: 10000,
  });

  if (isLoading) {
    return (
      <div role="status" aria-live="polite" className="rounded-3xl border border-indigo-100 bg-white/80 p-10 text-center">
        <p className="text-sm font-bold text-indigo-700">Loading your real-time camera summary...</p>
        <p className="mt-1 text-xs text-slate-500">Fetching live events and camera heartbeats from MySQL.</p>
      </div>
    );
  }

  if (isError) {
    return (
      <div role="alert" className="rounded-3xl border border-rose-200 bg-rose-50 p-6">
        <h2 className="text-base font-extrabold text-rose-800">Could not load dashboard</h2>
        <p className="mt-1 text-xs text-rose-700">{error?.message || "Backend API unreachable."}</p>
        <button
          onClick={() => refetch()}
          className="mt-3 rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white hover:bg-rose-700 focus:outline-none focus:ring-2 focus:ring-rose-400"
        >
          Retry Connection
        </button>
      </div>
    );
  }

  const d = data || {
    events_today: 0,
    high_severity_today: 0,
    false_alerts_marked_today: 0,
    cameras_total: 0,
    cameras_online: 0,
    cameras_offline: 0,
    recent_events: [],
  };

  const nextAction =
    d.cameras_total === 0
      ? { label: "Connect your first camera (< 15 min)", to: "/cameras/new", cta: "+ Add First Camera" }
      : d.cameras_offline > 0
        ? { label: `${d.cameras_offline} camera(s) offline — check power, RTSP URL, or edge agent`, to: "/sites", cta: "Fix Offline Cameras" }
        : d.high_severity_today > 0
          ? { label: `Review ${d.high_severity_today} high-severity event(s) and give thumbs feedback`, to: "/events", cta: "Review High-Risk Events" }
          : { label: "All connected cameras online. View today's owner report.", to: "/reports", cta: "Open Owner Report" };

  return (
    <div className="space-y-6">
      <Link to="/monitor" className="block rounded-2xl border border-indigo-200 bg-indigo-50 p-4 font-semibold text-indigo-800">Configure live business monitoring →</Link>
      {/* Owner-First 3-Question Summary */}
      <section aria-label="Owner Daily Summary" className="grid gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-indigo-200 bg-white/90 p-5 shadow-sm">
          <div className="mb-2 h-1.5 w-14 rounded-full bg-indigo-600" />
          <p className="text-xs font-black uppercase tracking-wider text-indigo-700">1. What Happened Today</p>
          <p className="mt-2 text-3xl font-black text-slate-900">{d.events_today}</p>
          <p className="mt-1 text-xs text-slate-600">
            Real detections logged across {d.cameras_online}/{d.cameras_total} online camera(s).
          </p>
        </div>

        <div className="rounded-2xl border border-amber-200 bg-white/90 p-5 shadow-sm">
          <div className="mb-2 h-1.5 w-14 rounded-full bg-amber-500" />
          <p className="text-xs font-black uppercase tracking-wider text-amber-700">2. What Is At Risk</p>
          <p className="mt-2 text-3xl font-black text-slate-900">{d.high_severity_today || 0}</p>
          <p className="mt-1 text-xs text-slate-600">
            High-severity alerts today · {d.cameras_offline} offline camera(s) · {d.false_alerts_marked_today || 0} false alarm(s) flagged.
          </p>
        </div>

        <div className="rounded-2xl border border-emerald-200 bg-white/90 p-5 shadow-sm flex flex-col justify-between">
          <div>
            <div className="mb-2 h-1.5 w-14 rounded-full bg-emerald-600" />
            <p className="text-xs font-black uppercase tracking-wider text-emerald-700">3. What Should I Do</p>
            <p className="mt-2 text-sm font-bold text-slate-800">{nextAction.label}</p>
          </div>
          <Link
            to={nextAction.to}
            className="mt-3 inline-flex w-fit items-center rounded-xl bg-indigo-600 px-4 py-2 text-xs font-extrabold text-white shadow hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-400"
          >
            {nextAction.cta} &rarr;
          </Link>
        </div>
      </section>

      {/* Camera Fix-It Banner when offline */}
      {d.cameras_offline > 0 && (
        <div role="status" className="rounded-2xl border border-rose-200 bg-rose-50/90 p-4">
          <p className="text-xs font-extrabold text-rose-800">
            Offline Camera Fix-It Checklist ({d.cameras_offline} offline):
          </p>
          <ol className="mt-1 list-decimal pl-5 text-xs text-rose-700 space-y-0.5">
            <li>Verify camera power and local Wi-Fi/LAN connection.</li>
            <li>Run Test Connection in Sites &amp; Cameras to check RTSP URL / credentials.</li>
            <li>Ensure the Edge Agent service is running and sending 30s heartbeats.</li>
          </ol>
        </div>
      )}

      <MarqueeTicker
        tone="indigo"
        items={[
          "REAL DB TELEMETRY ONLY · ZERO SIMULATED METRICS",
          "FACE BLUR ON BY DEFAULT · CLOUD AI OPT-IN ONLY",
          "ENGLISH / தமிழ் / हिन्दी SUPPORT",
        ]}
      />

      {/* Recent Real Events */}
      <section aria-label="Recent Events" className="glass-panel rounded-3xl border border-slate-200/90 p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-extrabold text-slate-900">Recent Events</h2>
            <p className="text-xs text-slate-600">Verified snapshots and clips stored from your cameras</p>
          </div>
          <div className="flex gap-2">
            <Link to="/reports" className="rounded-xl border border-indigo-200 bg-white px-3.5 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-50">
              Owner Report
            </Link>
            <Link to="/events" className="rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-indigo-700">
              View All Events &rarr;
            </Link>
          </div>
        </div>

        {d.recent_events.length === 0 ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/50 p-5">
            <div>
              <p className="text-sm font-extrabold text-slate-800">No events recorded today</p>
              <p className="text-xs text-slate-600">
                Add a camera and draw a zone to start receiving real alerts with snapshots and clips.
              </p>
            </div>
            <Link
              to="/cameras/new"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-extrabold text-white shadow hover:bg-indigo-700"
            >
              + Add Camera Wizard
            </Link>
          </div>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {d.recent_events.map((evt) => (
              <article key={evt.id} className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                {evt.snapshot_url && (
                  <ProtectedMedia
                    url={evt.snapshot_url}
                    alt={`${evt.type} snapshot from ${evt.camera_name || "camera"}`}
                    className="mb-2.5 aspect-video w-full rounded-xl bg-slate-900 object-cover"
                  />
                )}
                <div className="flex items-center justify-between text-xs">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-bold uppercase text-indigo-700">
                    {evt.type}
                  </span>
                  <span className="font-semibold text-slate-500">
                    {new Date(evt.occurred_at).toLocaleTimeString()}
                  </span>
                </div>
                <p className="mt-1.5 text-xs font-bold text-slate-800">{evt.camera_name || `Camera #${evt.camera_id}`}</p>
                {evt.meta_json?.confidence != null && (
                  <p className="mt-0.5 text-[11px] text-slate-500">Confidence: {Math.round(evt.meta_json.confidence * 100)}%</p>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
