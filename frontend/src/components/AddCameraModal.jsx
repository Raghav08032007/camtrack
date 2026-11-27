import React, { useEffect, useState } from "react";
import { createCamera, fetchBrands, tryCommonPaths } from "../api.js";

export default function AddCameraModal({ onClose, onCreated }) {
  const [mode, setMode] = useState("url");
  const [name, setName] = useState("");
  const [rtspUrl, setRtspUrl] = useState("rtsp://localhost:8554/test");
  const [brand, setBrand] = useState("generic");
  const [brands, setBrands] = useState([]);

  const [ip, setIp] = useState("");
  const [port, setPort] = useState("554");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [selectedPath, setSelectedPath] = useState("/stream1");

  const [discovering, setDiscovering] = useState(false);
  const [discoverResult, setDiscoverResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchBrands()
      .then((res) => setBrands(res.brands || []))
      .catch(() => {});
  }, []);

  async function handleTryPaths() {
    setError("");
    setDiscoverResult(null);
    if (!ip.trim()) {
      setError("Enter a camera IP or hostname first.");
      return;
    }
    setDiscovering(true);
    try {
      const res = await tryCommonPaths({
        ip: ip.trim(),
        port: Number(port) || 554,
        username,
        password,
        brand,
      });
      setDiscoverResult(res);
      if (res.found && res.working_path) {
        setSelectedPath(res.working_path);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setDiscovering(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    if (!name.trim()) {
      setError("Camera name is required.");
      return;
    }

    setSubmitting(true);
    try {
      const payload =
        mode === "url"
          ? { name: name.trim(), rtsp_url: rtspUrl.trim(), brand }
          : {
              name: name.trim(),
              ip: ip.trim(),
              port: Number(port) || 554,
              username,
              password,
              path: selectedPath.trim() || "/stream1",
              brand,
            };
      const created = await createCamera(payload);
      onCreated(created);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div className="animate-slide-up w-full max-w-xl rounded-3xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-extrabold text-slate-900">Add Camera</h2>
          <button onClick={onClose} className="rounded-lg px-2.5 py-1 text-sm font-semibold text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            Close
          </button>
        </div>

        <div className="mt-4 flex gap-1.5 rounded-2xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => setMode("url")}
            className={`flex-1 rounded-xl px-3 py-2 text-xs font-bold transition ${
              mode === "url" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            Direct RTSP URL
          </button>
          <button
            type="button"
            onClick={() => setMode("discover")}
            className={`flex-1 rounded-xl px-3 py-2 text-xs font-bold transition ${
              mode === "discover" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            IP + Credentials (Try Common Paths)
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="block text-xs font-bold text-slate-700">Camera Name</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Billing Counter Cam"
              className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700">
              Brand <span className="font-normal text-slate-400">(verify per camera model)</span>
            </label>
            <select
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              {(brands.length > 0
                ? brands
                : [
                    { key: "generic", label: "Generic / ONVIF" },
                    { key: "hikvision", label: "Hikvision-style" },
                    { key: "dahua", label: "Dahua-style" },
                    { key: "cp_plus", label: "CP Plus-style" },
                    { key: "reolink", label: "Reolink-style" },
                  ]
              ).map((b) => (
                <option key={b.key} value={b.key}>
                  {b.label}
                </option>
              ))}
            </select>
          </div>

          {mode === "url" ? (
            <div>
              <label className="block text-xs font-bold text-slate-700">RTSP URL</label>
              <input
                type="text"
                value={rtspUrl}
                onChange={(e) => setRtspUrl(e.target.value)}
                placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 font-mono text-sm text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
              />
            </div>
          ) : (
            <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 p-3.5">
              <div className="grid grid-cols-3 gap-2">
                <div className="col-span-2">
                  <label className="block text-xs font-bold text-slate-600">Camera IP / Host</label>
                  <input
                    type="text"
                    value={ip}
                    onChange={(e) => setIp(e.target.value)}
                    placeholder="192.168.1.50"
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-600">Port</label>
                  <input
                    type="number"
                    value={port}
                    onChange={(e) => setPort(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-bold text-slate-600">Username</label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="admin"
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-600">Password</label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••"
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm"
                  />
                </div>
              </div>

              <div className="flex items-end gap-2">
                <div className="flex-1">
                  <label className="block text-xs font-bold text-slate-600">RTSP Path</label>
                  <input
                    type="text"
                    value={selectedPath}
                    onChange={(e) => setSelectedPath(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 font-mono text-sm"
                  />
                </div>
                <button
                  type="button"
                  disabled={discovering}
                  onClick={handleTryPaths}
                  className="btn-3d rounded-xl bg-indigo-100 px-3.5 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-200 disabled:opacity-50"
                >
                  {discovering ? "Trying..." : "Try common paths"}
                </button>
              </div>

              {discoverResult && (
                <div className="max-h-36 space-y-1 overflow-y-auto rounded-xl border border-slate-200 bg-white p-2.5 text-xs">
                  <p className="font-bold text-slate-700">
                    {discoverResult.found
                      ? `Found working path: ${discoverResult.working_path}`
                      : "No common path succeeded. Check credentials or IP."}{" "}
                    <span className="font-normal text-slate-400">({discoverResult.note})</span>
                  </p>
                  {discoverResult.attempts.map((a, idx) => (
                    <div key={idx} className="flex items-center justify-between text-slate-500">
                      <span className="font-mono">{a.path}</span>
                      <span className={a.success ? "font-bold text-emerald-600" : "font-semibold text-rose-500"}>
                        {a.success ? "OK" : a.reason_code}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-semibold text-rose-700">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-600 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2 text-sm font-bold text-white shadow-lg shadow-indigo-500/25 disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Save Camera"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
