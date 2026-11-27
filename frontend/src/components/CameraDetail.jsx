import React, { useCallback, useEffect, useState } from "react";
import {
  createZone,
  deleteCamera,
  deleteZone,
  fetchCameraDetail,
  runQueueCheck,
  runSafetyCheck,
  scanCamera,
  snapshotUrl,
  testCamera,
} from "../api.js";
import StatusBadge from "./StatusBadge.jsx";
import ZoneCanvasDrawer from "./ZoneCanvasDrawer.jsx";

const ZONE_PRESETS = [
  {
    label: "Cash Counter (Center)",
    name: "Cash Counter",
    zone_type: "restricted",
    polygon: [
      { x: 0.25, y: 0.25 },
      { x: 0.75, y: 0.25 },
      { x: 0.75, y: 0.8 },
      { x: 0.25, y: 0.8 },
    ],
  },
  {
    label: "Entrance Gate (Left Half)",
    name: "Entrance Gate",
    zone_type: "entrance",
    polygon: [
      { x: 0.05, y: 0.1 },
      { x: 0.5, y: 0.1 },
      { x: 0.5, y: 0.9 },
      { x: 0.05, y: 0.9 },
    ],
  },
];

export default function CameraDetail({ cameraId, onBack, onDeleted, onEventCreated }) {
  const [camera, setCamera] = useState(null);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [scanMsg, setScanMsg] = useState("");
  const [snapTick, setSnapTick] = useState(Date.now());
  const [snapError, setSnapError] = useState(false);
  const [error, setError] = useState("");

  const loadDetail = useCallback(async () => {
    try {
      const data = await fetchCameraDetail(cameraId);
      setCamera(data);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [cameraId]);

  useEffect(() => {
    loadDetail();
    const detailTimer = setInterval(loadDetail, 15000);
    return () => clearInterval(detailTimer);
  }, [loadDetail]);

  useEffect(() => {
    const snapTimer = setInterval(() => {
      setSnapTick(Date.now());
    }, 2000);
    return () => clearInterval(snapTimer);
  }, []);

  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testCamera(cameraId);
      setTestResult(res);
      if (res.camera) {
        setCamera((prev) => ({ ...(prev || {}), ...res.camera }));
      }
      await loadDetail();
      setSnapTick(Date.now());
    } catch (err) {
      setTestResult({ success: false, reason_code: "ERROR", fix_message: err.message });
    } finally {
      setTesting(false);
    }
  }

  async function handleScan(simulate) {
    setScanning(true);
    setScanMsg("");
    try {
      const res = await scanCamera(cameraId, simulate);
      setScanMsg(`Logged: ${res.event.summary} (${res.event.severity.toUpperCase()})`);
      if (onEventCreated) onEventCreated(res.event);
    } catch (err) {
      setScanMsg(`Scan error: ${err.message}`);
    } finally {
      setScanning(false);
    }
  }

  async function handleQueueCheck(simulate) {
    setScanning(true);
    setScanMsg("");
    try {
      const res = await runQueueCheck(cameraId, simulate);
      const m = res.queue_metrics;
      setScanMsg(
        `Queue Check: peak ${m.peak_queue}, current ${m.current_queue}, walk-aways ${m.walkaway_count} (est. ₹${m.estimated_lost_rupees} lost)`
      );
      if (onEventCreated) onEventCreated(res.event);
    } catch (err) {
      setScanMsg(`Queue check error: ${err.message}`);
    } finally {
      setScanning(false);
    }
  }

  async function handleSafetyCheck(simulate, missingPpe) {
    setScanning(true);
    setScanMsg("");
    try {
      const res = await runSafetyCheck(cameraId, simulate, missingPpe);
      setScanMsg(`Safety Check: ${res.event.summary}`);
      if (onEventCreated) onEventCreated(res.event);
    } catch (err) {
      setScanMsg(`Safety check error: ${err.message}`);
    } finally {
      setScanning(false);
    }
  }

  async function handleAddPresetZone(preset) {
    try {
      await createZone(cameraId, {
        name: preset.name,
        zone_type: preset.zone_type,
        polygon: preset.polygon,
        after_hours_only: true,
      });
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDeleteZone(zoneId) {
    try {
      await deleteZone(zoneId);
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete() {
    if (!window.confirm(`Delete camera "${camera?.name}"?`)) return;
    try {
      await deleteCamera(cameraId);
      onDeleted();
    } catch (err) {
      setError(err.message);
    }
  }

  if (loading && !camera) {
    return <div className="p-10 text-center text-slate-500">Loading camera details...</div>;
  }

  if (error && !camera) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-rose-700">
        <p>{error}</p>
        <button onClick={onBack} className="mt-2 text-sm font-bold underline">
          Back to cameras
        </button>
      </div>
    );
  }

  const logs = camera?.health_logs || [];
  const zones = camera?.zones || [];

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="btn-3d rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-bold text-slate-700 shadow-sm hover:bg-slate-50"
          >
            &larr; Back
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-xl font-extrabold text-slate-900">{camera.name}</h2>
              <StatusBadge status={camera.health_status} />
            </div>
            <p className="font-mono text-xs text-slate-500">{camera.rtsp_url}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleTest}
            disabled={testing}
            className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-sm font-bold text-white shadow-md shadow-indigo-500/25 disabled:opacity-50"
          >
            {testing ? "Testing..." : "Test Connection"}
          </button>
          <button
            onClick={() => handleScan(false)}
            disabled={scanning}
            className="btn-3d rounded-xl bg-emerald-600 px-4 py-2 text-sm font-bold text-white shadow-md shadow-emerald-500/20 disabled:opacity-50"
          >
            {scanning ? "Scanning..." : "Scan Live Motion"}
          </button>
          <button
            onClick={() => handleScan(true)}
            disabled={scanning}
            className="btn-3d rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-sm font-bold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
          >
            Simulate Motion
          </button>
          <button
            onClick={() => handleQueueCheck(true)}
            disabled={scanning}
            className="btn-3d rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-sm font-bold text-amber-700 hover:bg-amber-100 disabled:opacity-50"
          >
            Simulate Queue Walk-Away
          </button>
          <button
            onClick={() => handleSafetyCheck(true, true)}
            disabled={scanning}
            className="btn-3d rounded-xl border border-fuchsia-200 bg-fuchsia-50 px-3.5 py-2 text-sm font-bold text-fuchsia-700 hover:bg-fuchsia-100 disabled:opacity-50"
          >
            Simulate PPE Check
          </button>
          <button
            onClick={handleDelete}
            className="btn-3d rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-bold text-rose-600 hover:bg-rose-100"
          >
            Delete
          </button>
        </div>
      </div>

      {testResult && (
        <div
          className={`rounded-2xl border p-4 text-sm font-medium ${
            testResult.success
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          {testResult.success ? (
            <p>
              <strong>Connection OK</strong> — {testResult.width}×{testResult.height}
              {testResult.fps ? ` @ ${testResult.fps} fps` : ""}
            </p>
          ) : (
            <p>
              <strong>{testResult.reason_code}:</strong> {testResult.fix_message}
            </p>
          )}
        </div>
      )}

      {scanMsg && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm font-semibold text-indigo-800">
          {scanMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="glass-panel card-3d lg:col-span-2 overflow-hidden rounded-2xl border border-slate-200">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 text-xs font-semibold text-slate-500">
            <span>Live Snapshot (auto-refreshes every 2s · privacy blur aware)</span>
            <span>{camera.width && camera.height ? `${camera.width}×${camera.height}` : "Resolution unknown"}</span>
          </div>
          <div className="relative flex aspect-video items-center justify-center bg-slate-900">
            <img
              src={snapshotUrl(camera.id, snapTick)}
              alt={camera.name}
              onLoad={() => setSnapError(false)}
              onError={() => setSnapError(true)}
              className={`h-full w-full object-contain ${snapError ? "hidden" : "block"}`}
            />
            {snapError && (
              <div className="p-6 text-center text-sm text-slate-300">
                Snapshot unavailable — stream is offline or unreachable.
              </div>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
            <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Health Score</p>
            <p className="mt-1 text-4xl font-extrabold text-indigo-700">
              {camera.health_score}
              <span className="text-base font-semibold text-slate-400"> / 100</span>
            </p>
            <p className="mt-3 text-xs font-bold uppercase tracking-wider text-slate-400">Reasons</p>
            <ul className="mt-2 space-y-1.5">
              {(camera.health_reasons || []).map((reason, i) => (
                <li key={i} className="rounded-xl bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700">
                  {reason}
                </li>
              ))}
            </ul>
          </div>

          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5">
            <p className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Phase 3 · Monitoring Zones ({zones.length})
            </p>
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {ZONE_PRESETS.map((p) => (
                <button
                  key={p.name}
                  onClick={() => handleAddPresetZone(p)}
                  className="btn-3d rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
                >
                  + {p.label}
                </button>
              ))}
            </div>
            <ul className="mt-3 space-y-1.5">
              {zones.map((z) => (
                <li
                  key={z.id}
                  className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-bold text-slate-800">{z.name}</span>
                    <span className="ml-2 text-slate-400">{z.zone_type}</span>
                  </div>
                  <button
                    onClick={() => handleDeleteZone(z.id)}
                    className="font-bold text-rose-500 hover:text-rose-700"
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      <div className="glass-panel rounded-2xl border border-slate-200 p-5">
        <h3 className="text-sm font-extrabold text-slate-900">
          Interactive Canvas Zone Drawer (Phase A · Supervision Polygon Zones)
        </h3>
        <p className="mb-3 text-xs text-slate-500">
          Plot custom queue, counter, or restricted-area polygons directly on the camera frame.
        </p>
        <ZoneCanvasDrawer
          zones={zones}
          onSaveZone={async (zonePayload) => {
            await createZone(cameraId, zonePayload);
            await loadDetail();
          }}
        />
      </div>

      <div className="glass-panel rounded-2xl border border-slate-200">
        <div className="border-b border-slate-100 px-5 py-3.5">
          <h3 className="text-sm font-bold text-slate-800">24-Hour Health Log</h3>
        </div>
        <div className="max-h-80 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-100 bg-slate-50 text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Checked At</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Score</th>
                <th className="px-4 py-2.5">Brightness</th>
                <th className="px-4 py-2.5">Blur Var</th>
                <th className="px-4 py-2.5">Frozen</th>
                <th className="px-4 py-2.5">Reasons</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    No health checks recorded yet. Click &ldquo;Test Connection&rdquo; or wait 60s.
                  </td>
                </tr>
              ) : (
                logs.map((entry) => (
                  <tr key={entry.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-2.5">
                      {new Date(entry.checked_at).toLocaleTimeString()}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={entry.health_status} />
                    </td>
                    <td className="px-4 py-2.5 font-bold">{entry.health_score}</td>
                    <td className="px-4 py-2.5">{entry.brightness ?? "—"}</td>
                    <td className="px-4 py-2.5">{entry.blur_variance ?? "—"}</td>
                    <td className="px-4 py-2.5">{entry.is_frozen ? "Yes" : "No"}</td>
                    <td className="px-4 py-2.5">{(entry.health_reasons || []).join("; ")}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
