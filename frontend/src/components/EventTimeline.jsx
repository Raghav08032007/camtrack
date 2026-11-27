import React, { useCallback, useEffect, useState } from "react";
import { evidencePackUrl, fetchEvents, sendEventFeedback } from "../api.js";

const SEV_STYLE = {
  high: "bg-rose-50 text-rose-700 border-rose-200",
  medium: "bg-amber-50 text-amber-700 border-amber-200",
  low: "bg-emerald-50 text-emerald-700 border-emerald-200",
};

export default function EventTimeline() {
  const [events, setEvents] = useState([]);
  const [stats, setStats] = useState({ total: 0, rated: 0, useful: 0, precision_pct: 100 });
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const res = await fetchEvents();
      setEvents(res.events || []);
      setStats(res.stats || { total: 0, rated: 0, useful: 0, precision_pct: 100 });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleFeedback(eventId, verdict) {
    await sendEventFeedback(eventId, verdict);
    await load();
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Event Timeline &amp; Per-Site Learning</h2>
          <p className="text-sm text-slate-500">
            Rate alerts 👍 or 👎 to tune accuracy for your site. Privacy face-blur is applied automatically.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="glass-panel rounded-2xl border border-emerald-200 px-4 py-2 text-xs">
            <span className="text-slate-500">Site Precision: </span>
            <span className="font-extrabold text-emerald-700">{stats.precision_pct}%</span>
            <span className="ml-1 text-slate-400">({stats.rated} rated)</span>
          </div>
          <button
            onClick={load}
            className="btn-3d rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-slate-700 shadow-sm"
          >
            Refresh
          </button>
        </div>
      </div>

      {loading ? (
        <div className="glass-panel rounded-2xl border border-slate-200 p-10 text-center text-slate-500">
          Loading events...
        </div>
      ) : events.length === 0 ? (
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-12 text-center">
          <p className="text-base font-bold text-slate-800">No events logged yet</p>
          <p className="mt-1 text-sm text-slate-500">
            Open any camera and click <strong>Scan Live Motion</strong> or <strong>Simulate Motion</strong> to test the
            Phase 2–3 pipeline.
          </p>
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {events.map((evt) => (
            <div
              key={evt.id}
              className="glass-panel card-3d flex flex-col justify-between overflow-hidden rounded-2xl border border-slate-200"
            >
              {evt.snapshot_b64 && (
                <div className="relative aspect-video bg-slate-900">
                  <img
                    src={`data:image/jpeg;base64,${evt.snapshot_b64}`}
                    alt={evt.summary}
                    className="h-full w-full object-cover"
                  />
                  <span
                    className={`absolute left-3 top-3 rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                      SEV_STYLE[evt.severity] || SEV_STYLE.low
                    }`}
                  >
                    {evt.event_type.replace("_", " ")}
                  </span>
                </div>
              )}

              <div className="flex flex-1 flex-col justify-between p-4">
                <div>
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span className="font-bold text-indigo-600">{evt.camera_name || `Cam #${evt.camera_id}`}</span>
                    <span>{new Date(evt.created_at).toLocaleTimeString()}</span>
                  </div>
                  <p className="mt-1.5 text-sm font-bold text-slate-900">{evt.summary}</p>
                  <div className="mt-2 flex flex-wrap gap-2 text-[11px] font-semibold text-slate-500">
                    <span>Conf: {(evt.confidence * 100).toFixed(0)}%</span>
                    {evt.faces_blurred > 0 && (
                      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-700">
                        {evt.faces_blurred} face(s) blurred
                      </span>
                    )}
                    {evt.estimated_rupee_impact > 0 && (
                      <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-700">
                        Est. ₹{evt.estimated_rupee_impact} at risk
                      </span>
                    )}
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                  <button
                    onClick={() => handleFeedback(evt.id, "useful")}
                    className={`btn-3d flex-1 rounded-xl border px-3 py-1.5 text-xs font-bold ${
                      evt.feedback === "useful"
                        ? "border-emerald-500 bg-emerald-500 text-white"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-emerald-50"
                    }`}
                  >
                    👍 Useful
                  </button>
                  <button
                    onClick={() => handleFeedback(evt.id, "false_alarm")}
                    className={`btn-3d flex-1 rounded-xl border px-3 py-1.5 text-xs font-bold ${
                      evt.feedback === "false_alarm"
                        ? "border-rose-500 bg-rose-500 text-white"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-rose-50"
                    }`}
                  >
                    👎 False Alarm
                  </button>
                  <a
                    href={evidencePackUrl(evt.id)}
                    download
                    className="btn-3d w-full rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-center text-xs font-bold text-indigo-700 hover:bg-indigo-100"
                  >
                    🔒 Download Evidence Pack (ZIP + SHA-256)
                  </a>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
