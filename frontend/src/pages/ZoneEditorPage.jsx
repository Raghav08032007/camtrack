import React, { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api, getToken } from "../api.js";

export default function ZoneEditorPage() {
  const { id } = useParams();
  const qc = useQueryClient();
  const canvasRef = useRef(null);

  const [snapUrl, setSnapUrl] = useState("");
  const [points, setPoints] = useState([]);
  const [name, setName] = useState("");
  const [zoneType, setZoneType] = useState("intrusion");
  const [err, setErr] = useState("");

  const { data: camData } = useQuery({
    queryKey: ["camera", id],
    queryFn: () => api.getCamera(id),
  });

  const createZoneMut = useMutation({
    mutationFn: (payload) => api.createZone(id, payload),
    onSuccess: () => {
      setPoints([]);
      setName("");
      qc.invalidateQueries({ queryKey: ["camera", id] });
    },
    onError: (e) => setErr(e.message),
  });

  const deleteZoneMut = useMutation({
    mutationFn: api.deleteZone,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["camera", id] }),
  });

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    async function loadSnap() {
      try {
        const res = await fetch(`/api/cameras/${id}/snapshot`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (!res.ok) return;
        const blob = await res.blob();
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setSnapUrl(objectUrl);
      } catch {
        // Offline stream shows blank canvas grid
      }
    }
    loadSnap();
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);

  const zones = camData?.zones || [];

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    zones.forEach((z) => {
      const poly = z.polygon_json || [];
      if (poly.length < 2) return;
      ctx.beginPath();
      ctx.moveTo(poly[0].x * w, poly[0].y * h);
      poly.slice(1).forEach((p) => ctx.lineTo(p.x * w, p.y * h));
      if (z.type !== "line" && poly.length >= 3) {
        ctx.closePath();
        ctx.fillStyle = "rgba(16, 185, 129, 0.25)";
        ctx.fill();
      }
      ctx.strokeStyle = z.type === "line" ? "#ec4899" : "#10b981";
      ctx.lineWidth = 2.5;
      ctx.stroke();
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 12px sans-serif";
      ctx.fillText(`${z.name} (${z.type})`, poly[0].x * w + 6, poly[0].y * h + 16);
    });

    if (points.length > 0) {
      ctx.beginPath();
      ctx.moveTo(points[0].x * w, points[0].y * h);
      points.slice(1).forEach((p) => ctx.lineTo(p.x * w, p.y * h));
      if (zoneType !== "line" && points.length >= 3) {
        ctx.closePath();
        ctx.fillStyle = "rgba(99, 102, 241, 0.28)";
        ctx.fill();
      }
      ctx.strokeStyle = "#6366f1";
      ctx.lineWidth = 2.5;
      ctx.stroke();
      points.forEach((p) => {
        ctx.beginPath();
        ctx.arc(p.x * w, p.y * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = "#4f46e5";
        ctx.fill();
      });
    }
  }, [points, zones, zoneType]);

  function handleCanvasClick(e) {
    const rect = canvasRef.current.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setPoints((prev) => [...prev, { x: Number(x.toFixed(4)), y: Number(y.toFixed(4)) }]);
    setErr("");
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-900">
          Zone Editor · {camData?.name || `Camera #${id}`}
        </h2>
        <p className="text-sm text-slate-500">
          Click on the snapshot to draw an intrusion polygon, counting zone, or crossing line.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 glass-panel card-3d rounded-3xl border border-slate-200 p-4 space-y-3">
          <div className="relative aspect-video w-full overflow-hidden rounded-2xl bg-slate-900">
            {snapUrl ? (
              <img src={snapUrl} alt="Snapshot" className="h-full w-full object-contain" />
            ) : (
              <div className="flex h-full w-full items-center justify-center text-xs font-semibold text-slate-400">
                Snapshot unavailable — click here to draw points or click &ldquo;Full Frame&rdquo; below
              </div>
            )}
            <canvas
              ref={canvasRef}
              width={640}
              height={360}
              onClick={handleCanvasClick}
              className="absolute inset-0 h-full w-full cursor-crosshair"
            />
          </div>

          <div className="grid gap-2 sm:grid-cols-3">
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Zone name (e.g. Cash Counter)"
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <select
              value={zoneType}
              onChange={(e) => setZoneType(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            >
              <option value="intrusion">Intrusion (Polygon)</option>
              <option value="line">Line Crossing (2 Points)</option>
              <option value="count">Occupancy Count (Polygon)</option>
              <option value="queue">Service Flow: Waiting Area</option>
              <option value="service">Service Flow: Guest Service Area</option>
              <option value="exit">Service Flow: Exit Area</option>
              <option value="counter">Service Flow: Staff-side Counter</option>
              <option value="dwell">Dwell Area</option>
              <option value="gate">Vehicle Gate</option>
            </select>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => {
                  setErr("");
                  if (zoneType === "line") {
                    setPoints([
                      { x: 0.1, y: 0.5 },
                      { x: 0.9, y: 0.5 },
                    ]);
                  } else {
                    setPoints([
                      { x: 0.05, y: 0.05 },
                      { x: 0.95, y: 0.05 },
                      { x: 0.95, y: 0.95 },
                      { x: 0.05, y: 0.95 },
                    ]);
                  }
                }}
                className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-bold text-emerald-700 hover:bg-emerald-100"
              >
                Full Frame
              </button>
              <button
                type="button"
                onClick={() =>
                  createZoneMut.mutate({
                    name: name.trim(),
                    type: zoneType,
                    polygon_json: points,
                    schedule_json: { always: true },
                  })
                }
                className="btn-3d flex-1 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-bold text-white"
              >
                Save Zone
              </button>
              <button
                type="button"
                onClick={() => setPoints([])}
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600"
              >
                Clear
              </button>
            </div>
          </div>
          {err && <p className="text-xs font-bold text-rose-600">{err}</p>}
        </div>

        <div className="glass-panel rounded-3xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">
            Saved Zones ({zones.length})
          </h3>
          {zones.length === 0 ? (
            <p className="text-xs text-slate-500">No zones drawn yet.</p>
          ) : (
            <ul className="space-y-2">
              {zones.map((z) => (
                <li
                  key={z.id}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs"
                >
                  <div>
                    <p className="font-bold text-slate-800">{z.name}</p>
                    <p className="text-slate-400">{z.type}</p>
                  </div>
                  <button
                    onClick={() => deleteZoneMut.mutate(z.id)}
                    className="font-bold text-rose-500 hover:text-rose-700"
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
