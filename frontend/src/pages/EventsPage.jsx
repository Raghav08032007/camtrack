import ProtectedMedia from "../components/ProtectedMedia.jsx";
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";

export default function EventsPage() {
  const qc = useQueryClient();
  const [filters, setFilters] = useState({ camera_id: "", type: "", severity: "", start_date: "", end_date: "" });
  const [activeClipUrl, setActiveClipUrl] = useState("");

  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const { data: precisionData } = useQuery({ queryKey: ["learningPrecision"], queryFn: api.learningPrecision });
  const { data: eventsData, isLoading } = useQuery({
    queryKey: ["events", filters],
    queryFn: () => api.listEvents(filters),
    refetchInterval: 10000,
  });

  const fbMut = useMutation({
    mutationFn: ({ id, feedback }) => api.feedbackEvent(id, feedback),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: ["learningPrecision"] });
    },
  });

  const caseMut = useMutation({
    mutationFn: (evt) => api.createCase({ event_id: evt.id, priority: evt.severity }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cases"] }),
  });

  const events = eventsData?.events || [];
  const cameras = camsData?.cameras || [];

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Event Timeline</h2>
          <p className="text-sm text-slate-500">Filter detections, replay recorded clips, and rate 👍/👎 accuracy.</p>
        </div>
        {precisionData && (
          <div className="glass-panel rounded-2xl border border-emerald-200 px-4 py-2 text-xs">
            <span className="text-slate-500">Site Precision: </span>
            <span className="font-extrabold text-emerald-700">{precisionData.precision_pct == null ? "Not rated yet" : `${precisionData.precision_pct}%`}</span>
            <span className="ml-2 text-slate-400">({precisionData.tuning_recommendation})</span>
          </div>
        )}
      </div>

      {/* Filters */}
      <div className="glass-panel grid gap-3 rounded-2xl border border-slate-200 p-4 sm:grid-cols-5">
        <select
          value={filters.camera_id}
          onChange={(e) => setFilters({ ...filters, camera_id: e.target.value })}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
        >
          <option value="">All Cameras</option>
          {cameras.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          value={filters.type}
          onChange={(e) => setFilters({ ...filters, type: e.target.value })}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
        >
          <option value="">All Types</option>
          <option value="intrusion">Intrusion</option>
          <option value="line">Line Crossing</option>
          <option value="count">Count</option>
        </select>

        <select
          value={filters.severity}
          onChange={(e) => setFilters({ ...filters, severity: e.target.value })}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
        >
          <option value="">All Severities</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <input
          type="date"
          value={filters.start_date}
          onChange={(e) => setFilters({ ...filters, start_date: e.target.value })}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
        />
        <input
          type="date"
          value={filters.end_date}
          onChange={(e) => setFilters({ ...filters, end_date: e.target.value })}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
        />
      </div>

      {isLoading ? (
        <div className="p-10 text-center text-slate-500">Loading events...</div>
      ) : events.length === 0 ? (
        <div className="glass-panel rounded-3xl border border-slate-200 p-10 text-center text-sm text-slate-500">
          No events match your filters.
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {events.map((evt) => (
            <div key={evt.id} className="glass-panel card-3d flex flex-col justify-between overflow-hidden rounded-2xl border border-slate-200">
              <div className="relative aspect-video bg-slate-900">
                {evt.snapshot_url ? (
                  <ProtectedMedia url={evt.snapshot_url} alt={evt.type} className="h-full w-full object-cover" />
                ) : (
                  <div className="flex h-full items-center justify-center text-xs text-slate-400">No Snapshot</div>
                )}
                <span className="absolute left-3 top-3 rounded-full bg-white/90 px-2.5 py-0.5 text-[11px] font-bold uppercase text-indigo-700">
                  {evt.type} · {evt.severity}
                </span>
              </div>

              <div className="p-4 space-y-3">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span className="font-bold text-slate-800">{evt.camera_name || `Cam #${evt.camera_id}`}</span>
                  <span>{new Date(evt.occurred_at).toLocaleString()}</span>
                </div>

                {evt.clip_url && (
                  <button
                    onClick={() => setActiveClipUrl(evt.clip_url)}
                    className="btn-3d w-full rounded-xl bg-indigo-50 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
                  >
                    ▶ Play clip
                  </button>
                )}

                <button
                  onClick={() => api.downloadBlob(`/events/${evt.id}/evidence-pack`, `evidence_event_${evt.id}.zip`)}
                  className="btn-3d w-full rounded-xl border border-indigo-200 bg-white py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-50"
                >
                  🔒 Evidence Pack (ZIP + SHA-256)
                </button>
                <button
                  onClick={() => caseMut.mutate(evt)}
                  className="btn-3d w-full rounded-xl border border-amber-200 bg-amber-50 py-1.5 text-xs font-bold text-amber-800 hover:bg-amber-100"
                >
                  📁 Open Incident Case
                </button>

                <div className="flex gap-2">
                  <button
                    onClick={() => fbMut.mutate({ id: evt.id, feedback: "up" })}
                    className={`btn-3d flex-1 rounded-xl border py-1.5 text-xs font-bold ${
                      evt.feedback === "up"
                        ? "border-emerald-500 bg-emerald-500 text-white"
                        : "border-slate-200 bg-white text-slate-700"
                    }`}
                  >
                    👍
                  </button>
                  <button
                    onClick={() => fbMut.mutate({ id: evt.id, feedback: "down" })}
                    className={`btn-3d flex-1 rounded-xl border py-1.5 text-xs font-bold ${
                      evt.feedback === "down"
                        ? "border-rose-500 bg-rose-500 text-white"
                        : "border-slate-200 bg-white text-slate-700"
                    }`}
                  >
                    👎
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeClipUrl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-2xl rounded-3xl bg-white p-4 shadow-2xl space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-extrabold text-slate-900">Event clip</h3>
              <button onClick={() => setActiveClipUrl("")} className="text-xs font-bold text-slate-500">
                Close
              </button>
            </div>
            <ProtectedMedia video url={activeClipUrl} controls autoPlay className="aspect-video w-full rounded-2xl bg-black" />
          </div>
        </div>
      )}
    </div>
  );
}
