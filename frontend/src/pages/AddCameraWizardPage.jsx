import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, getToken } from "../api.js";

export default function AddCameraWizardPage() {
  const nav = useNavigate();
  const { data: sitesData } = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const { data: presetsData } = useQuery({ queryKey: ["rtsp-presets"], queryFn: api.rtspPresets });
  const sites = sitesData?.sites || [];
  const presets = presetsData?.presets || [];

  const [name, setName] = useState("");
  const [presetId, setPresetId] = useState("hikvision");
  const [camIp, setCamIp] = useState("192.168.1.100");
  const [camUser, setCamUser] = useState("admin");
  const [camPass, setCamPass] = useState("");
  const [rtspUrl, setRtspUrl] = useState("rtsp://localhost:8554/test");
  const [siteId, setSiteId] = useState("");
  const [testResult, setTestResult] = useState(null);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedCamId, setSavedCamId] = useState(null);
  const [err, setErr] = useState("");

  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    setErr("");
    try {
      const res = await api.testRawUrl(rtspUrl);
      setTestResult(res);
    } catch (e) {
      setErr(e.message);
    } finally {
      setTesting(false);
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setErr("");
    try {
      const cam = await api.createCamera({
        name,
        rtsp_url: rtspUrl,
        site_id: siteId || (sites[0]?.id ?? null),
      });
      setSavedCamId(cam.id);
      await api.testCamera(cam.id);
      nav(`/cameras/${cam.id}/zones`);
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6 animate-slide-up">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-900">Add Camera Wizard</h2>
        <p className="text-sm text-slate-500">
          Enter your RTSP stream URL, test connectivity, preview live snapshot, and save.
        </p>
      </div>

      <form onSubmit={handleSave} className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <div>
          <label className="block text-xs font-bold text-slate-700">Camera Name</label>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Entrance Test Cam"
            className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-bold text-slate-700">Site</label>
          <select
            value={siteId}
            onChange={(e) => setSiteId(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
          >
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-bold text-slate-700">Brand Preset Builder (Optional)</label>
          <div className="mt-1 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <select
              value={presetId}
              onChange={(e) => setPresetId(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs col-span-2"
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.brand}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={camIp}
              onChange={(e) => setCamIp(e.target.value)}
              placeholder="Camera IP"
              className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                try {
                  const res = await api.buildRtspPreset({
                    preset_id: presetId,
                    ip: camIp,
                    user: camUser,
                    password: camPass,
                  });
                  setRtspUrl(res.rtsp_url);
                } catch (err) {
                  setErr(err.message);
                }
              }}
              className="rounded-xl bg-slate-800 px-3 py-2 text-xs font-bold text-white"
            >
              Fill URL
            </button>
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <input
              type="text"
              value={camUser}
              onChange={(e) => setCamUser(e.target.value)}
              placeholder="Camera username (admin)"
              className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs"
            />
            <input
              type="password"
              value={camPass}
              onChange={(e) => setCamPass(e.target.value)}
              placeholder="Camera password"
              className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold text-slate-700">RTSP URL</label>
          <div className="mt-1 flex gap-2">
            <input
              type="text"
              required
              value={rtspUrl}
              onChange={(e) => setRtspUrl(e.target.value)}
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 font-mono text-sm"
            />
            <button
              type="button"
              onClick={handleTest}
              disabled={testing}
              className="btn-3d rounded-xl bg-indigo-100 px-4 py-2 text-xs font-bold text-indigo-700"
            >
              {testing ? "Testing..." : "Test Connection"}
            </button>
          </div>
        </div>

        {testResult && (
          <div
            className={`rounded-2xl border p-3.5 text-xs font-semibold ${
              testResult.success
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-800"
            }`}
          >
            {testResult.success
              ? `Stream OK (${testResult.width}×${testResult.height}${testResult.fps ? ` @ ${testResult.fps} fps` : ""})`
              : `${testResult.reason_code}: ${testResult.fix_message}`}
          </div>
        )}

        {savedCamId && (
          <img
            src={`/api/cameras/${savedCamId}/snapshot?token=${getToken()}`}
            alt="Live preview"
            className="aspect-video w-full rounded-2xl bg-slate-900 object-contain"
          />
        )}

        {err && <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-bold text-rose-600">{err}</p>}

        <button
          type="submit"
          disabled={saving}
          className="btn-3d w-full rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-sm font-bold text-white shadow-lg"
        >
          {saving ? "Saving..." : "Save & Open Zone Editor"}
        </button>
      </form>
    </div>
  );
}
