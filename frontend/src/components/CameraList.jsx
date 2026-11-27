import React from "react";
import StatusBadge from "./StatusBadge.jsx";

export default function CameraList({ cameras, loading, onSelect, onRefresh, onOpenAdd }) {
  const okCount = cameras.filter((c) => c.health_status === "OK").length;
  const degradedCount = cameras.filter((c) => c.health_status === "DEGRADED").length;

  return (
    <div className="space-y-6 animate-slide-up">
      {/* Vibrant 3D Hero Summary */}
      <div className="relative overflow-hidden rounded-3xl border border-indigo-100 bg-gradient-to-br from-indigo-600 via-violet-600 to-fuchsia-500 p-6 text-white shadow-xl shadow-indigo-500/20">
        <div className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-white/15 blur-2xl" />
        <div className="pointer-events-none absolute -bottom-12 left-1/3 h-40 w-40 rounded-full bg-cyan-300/20 blur-2xl" />
        <div className="relative flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/20 px-3 py-1 text-xs font-bold uppercase tracking-wider backdrop-blur-md">
              Live Edge Monitor
            </span>
            <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-3xl">
              Your Cameras, Always Accountable
            </h2>
            <p className="mt-1 text-sm text-indigo-100">
              {cameras.length} connected · {okCount} healthy · {degradedCount} degraded · 60s auto-health checks
            </p>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              onClick={onRefresh}
              className="btn-3d rounded-xl border border-white/30 bg-white/15 px-4 py-2.5 text-sm font-semibold text-white backdrop-blur-md hover:bg-white/25"
            >
              Refresh
            </button>
            <button
              onClick={onOpenAdd}
              className="btn-3d rounded-xl bg-white px-5 py-2.5 text-sm font-bold text-indigo-700 shadow-lg shadow-indigo-950/20 hover:bg-indigo-50"
            >
              + Add Camera
            </button>
          </div>
        </div>
      </div>

      {loading && cameras.length === 0 ? (
        <div className="glass-panel rounded-2xl border border-slate-200 p-10 text-center text-slate-500">
          Loading cameras...
        </div>
      ) : cameras.length === 0 ? (
        <div className="glass-panel card-3d rounded-3xl border-2 border-dashed border-indigo-200 p-12 text-center">
          <p className="text-lg font-bold text-slate-800">No cameras connected yet</p>
          <p className="mt-1.5 text-sm text-slate-500">
            Add{" "}
            <code className="rounded-md bg-indigo-50 px-2 py-0.5 font-mono text-indigo-700">
              rtsp://localhost:8554/test
            </code>{" "}
            or use &ldquo;Try common paths&rdquo; for any IP camera.
          </p>
          <button
            onClick={onOpenAdd}
            className="btn-3d mt-5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-6 py-2.5 text-sm font-bold text-white shadow-lg shadow-indigo-500/30"
          >
            Connect First Camera
          </button>
        </div>
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {cameras.map((cam, idx) => (
            <button
              key={cam.id}
              onClick={() => onSelect(cam.id)}
              style={{ animationDelay: `${idx * 50}ms` }}
              className="glass-panel card-3d animate-slide-up group flex flex-col justify-between rounded-2xl border border-slate-200/80 p-5 text-left"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-base font-bold text-slate-900 group-hover:text-indigo-600">
                      {cam.name}
                    </h3>
                    <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      {cam.brand}
                    </p>
                  </div>
                  <StatusBadge status={cam.health_status} />
                </div>

                <p className="truncate rounded-xl border border-slate-200/70 bg-slate-50 px-3 py-1.5 font-mono text-xs text-slate-600">
                  {cam.rtsp_url}
                </p>
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3.5 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-slate-500">Health</span>
                  <span className="rounded-lg bg-indigo-50 px-2 py-0.5 font-extrabold text-indigo-700">
                    {cam.health_score}/100
                  </span>
                </div>
                <div className="font-medium text-slate-500">
                  {cam.width && cam.height ? `${cam.width}×${cam.height}` : "Tap to test"}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
