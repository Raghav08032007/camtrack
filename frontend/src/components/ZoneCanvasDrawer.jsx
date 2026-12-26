import React, { useEffect, useRef, useState } from "react";

export default function ZoneCanvasDrawer({ zones = [], onSaveZone }) {
  const canvasRef = useRef(null);
  const [points, setPoints] = useState([]);
  const [name, setName] = useState("");
  const [zoneType, setZoneType] = useState("queue");
  const [afterHoursOnly, setAfterHoursOnly] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // Draw saved zones
    zones.forEach((z) => {
      const poly = z.polygon || [];
      if (poly.length < 3) return;
      ctx.beginPath();
      ctx.moveTo(poly[0].x * w, poly[0].y * h);
      poly.slice(1).forEach((p) => ctx.lineTo(p.x * w, p.y * h));
      ctx.closePath();
      ctx.fillStyle = z.zone_type === "queue" ? "rgba(16, 185, 129, 0.22)" : "rgba(249, 115, 22, 0.22)";
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = z.zone_type === "queue" ? "#10b981" : "#f97316";
      ctx.stroke();

      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 12px sans-serif";
      ctx.fillText(`${z.name} (${z.zone_type})`, poly[0].x * w + 6, poly[0].y * h + 16);
    });

    // Draw active polygon in progress
    if (points.length > 0) {
      ctx.beginPath();
      ctx.moveTo(points[0].x * w, points[0].y * h);
      points.slice(1).forEach((p) => ctx.lineTo(p.x * w, p.y * h));
      if (points.length >= 3) {
        ctx.closePath();
        ctx.fillStyle = "rgba(99, 102, 241, 0.28)";
        ctx.fill();
      }
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = "#6366f1";
      ctx.stroke();

      points.forEach((p) => {
        ctx.beginPath();
        ctx.arc(p.x * w, p.y * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = "#4f46e5";
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      });
    }
  }, [points, zones]);

  function handleCanvasClick(e) {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setPoints((prev) => [...prev, { x: Number(x.toFixed(4)), y: Number(y.toFixed(4)) }]);
    setErr("");
  }

  async function handleSave() {
    if (!name.trim()) {
      setErr("Enter a zone name first.");
      return;
    }
    if (points.length < 3) {
      setErr("Click at least 3 points on the canvas to form a zone.");
      return;
    }
    setSaving(true);
    setErr("");
    try {
      await onSaveZone({
        name: name.trim(),
        zone_type: zoneType,
        polygon: points,
        after_hours_only: afterHoursOnly,
      });
      setPoints([]);
      setName("");
    } catch (e) {
      setErr(e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-3">
      <div className="relative aspect-video w-full overflow-hidden rounded-control border border-indigo-200 bg-slate-900">
        <canvas
          ref={canvasRef}
          width={640}
          height={360}
          onClick={handleCanvasClick}
          className="h-full w-full cursor-crosshair"
        />
        <div className="pointer-events-none absolute bottom-2 left-2 rounded-lg bg-slate-950/75 px-2.5 py-1 text-xs font-semibold text-white">
          Click on the canvas to plot polygon points ({points.length} placed)
        </div>
      </div>

      <div className="grid gap-2 sm:grid-cols-4">
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Zone name (e.g. Queue Area)"
          className="rounded-control border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs sm:col-span-2"
        />
        <select
          value={zoneType}
          onChange={(e) => setZoneType(e.target.value)}
          className="rounded-control border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs"
        >
          <option value="queue">Queue / Walk-Away</option>
          <option value="restricted">Restricted Zone</option>
          <option value="counter">Cash Counter</option>
          <option value="entrance">Entrance</option>
        </select>
        <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
          <input
            type="checkbox"
            checked={afterHoursOnly}
            onChange={(e) => setAfterHoursOnly(e.target.checked)}
            className="accent-indigo-600"
          />
          After-hours
        </label>
      </div>

      {err && <p className="text-xs font-semibold text-rose-700">{err}</p>}

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={handleSave}
          disabled={saving}
          className="rounded-control bg-indigo-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-sm disabled:opacity-50"
        >
          {saving ? "Saving..." : "Save Drawn Zone"}
        </button>
        <button
          type="button"
          onClick={() => setPoints((p) => p.slice(0, -1))}
          disabled={points.length === 0}
          className="rounded-control border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 disabled:opacity-40"
        >
          Undo Point
        </button>
        <button
          type="button"
          onClick={() => setPoints([])}
          disabled={points.length === 0}
          className="rounded-control border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 disabled:opacity-40"
        >
          Clear
        </button>
      </div>
    </div>
  );
}
