import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, getToken } from "../api.js";
import HlsPlayer from "../components/HlsPlayer.jsx";

export default function SitesCamerasPage() {
  const qc = useQueryClient();
  const [siteName, setSiteName] = useState("");
  const [siteAddress, setSiteAddress] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [liveStream, setLiveStream] = useState(null);

  const { data: sitesData } = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras, refetchInterval: 10000 });

  const createSiteMut = useMutation({
    mutationFn: api.createSite,
    onSuccess: () => {
      setSiteName("");
      setSiteAddress("");
      qc.invalidateQueries({ queryKey: ["sites"] });
    },
  });

  const deleteCamMut = useMutation({
    mutationFn: api.deleteCamera,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cameras"] }),
  });

  const testCamMut = useMutation({
    mutationFn: api.testCamera,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cameras"] }),
  });

  const queueMut = useMutation({
    mutationFn: (camId) => api.queueCheck(camId),
    onSuccess: (res) => {
      setActionMsg(`Queue Check (live frames): ${res.queue_metrics.walkaway_count} walk-away(s), queue now ${res.queue_metrics.current_queue}`);
      qc.invalidateQueries({ queryKey: ["events"] });
    },
    onError: (err) => setActionMsg(`Queue Check failed: ${err.message}`),
  });

  const safetyMut = useMutation({
    mutationFn: (camId) => api.safetyCheck(camId),
    onSuccess: (res) => {
      setActionMsg(`Safety Check (live frame): ${res.event.type} logged`);
      qc.invalidateQueries({ queryKey: ["events"] });
    },
    onError: (err) => setActionMsg(`Safety Check failed: ${err.message}`),
  });

  const coachMut = useMutation({
    mutationFn: (camId) => api.placementCoach(camId),
    onSuccess: (res) => {
      setActionMsg(`Placement Coach (${res.verdict} · ${res.placement_score}/100): ${res.advice.join(" ")}`);
    },
    onError: (err) => setActionMsg(`Placement Coach: ${err.message}`),
  });

  const sites = sitesData?.sites || [];
  const cameras = camsData?.cameras || [];

  return (
    <div className="space-y-8 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Sites &amp; Cameras</h2>
          <p className="text-sm text-slate-500">Manage branches, RTSP cameras, and zone rules.</p>
        </div>
        <Link
          to="/cameras/new"
          className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-bold text-white shadow-md"
        >
          + Add Camera Wizard
        </Link>
      </div>

      {/* Sites */}
      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-4">
        <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Sites ({sites.length})</h3>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (siteName.trim()) createSiteMut.mutate({ name: siteName.trim(), address: siteAddress.trim() });
          }}
          className="flex flex-wrap gap-2"
        >
          <input
            type="text"
            value={siteName}
            onChange={(e) => setSiteName(e.target.value)}
            placeholder="New site name (e.g. Koramangala Branch)"
            className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={siteAddress}
            onChange={(e) => setSiteAddress(e.target.value)}
            placeholder="City / Address"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            className="btn-3d rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white"
          >
            + Add Site
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {sites.map((s) => (
            <span
              key={s.id}
              className="rounded-xl border border-indigo-100 bg-indigo-50/70 px-3 py-1.5 text-xs font-bold text-indigo-800"
            >
              {s.name} {s.address ? `· ${s.address}` : ""}
            </span>
          ))}
        </div>
      </div>

      {/* Cameras */}
      {liveStream && (
        <div className="glass-panel rounded-2xl border border-indigo-200 p-4 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-extrabold text-slate-900">Live Preview — {liveStream.camera_name}</h3>
            <div className="flex items-center gap-2">
              <button
                onClick={async () => {
                  try {
                    setActionMsg("Analyzing live camera frame with Gemini AI...");
                    const res = await api.geminiAnalyzeCamera(liveStream.camera_id);
                    setActionMsg(`Gemini Vision (${res.model || res.provider}): ${res.answer}`);
                  } catch (err) {
                    setActionMsg(`Gemini Vision: ${err.message}`);
                  }
                }}
                className="btn-3d rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-3 py-1 text-xs font-extrabold text-white shadow"
              >
                Analyze with Gemini AI
              </button>
              <button
                onClick={() => setLiveStream(null)}
                className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-600"
              >
                Close
              </button>
            </div>
          </div>
          <HlsPlayer
            hlsUrl={liveStream.hls_url}
            mjpegUrl={liveStream.mjpeg_url}
            snapshotUrl={liveStream.snapshot_url}
            token={getToken()}
            cameraName={liveStream.camera_name}
          />
        </div>
      )}
      {actionMsg && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs font-bold text-indigo-800">
          {actionMsg}
        </div>
      )}
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {cameras.map((cam) => (
          <div key={cam.id} className="glass-panel card-3d flex flex-col justify-between rounded-2xl border border-slate-200 p-5">
            <div>
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-base font-extrabold text-slate-900">{cam.name}</h3>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                    cam.status === "online"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : "border-rose-200 bg-rose-50 text-rose-700"
                  }`}
                >
                  {cam.status}
                </span>
              </div>
              <p className="mt-2 truncate rounded-lg bg-slate-50 px-2.5 py-1 font-mono text-xs text-slate-600">
                {cam.rtsp_url}
              </p>
              <p className="mt-2 text-xs text-slate-500">
                {cam.resolution || "No resolution"} {cam.fps ? `· ${cam.fps} fps` : ""}
              </p>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
              <Link
                to={`/cameras/${cam.id}/zones`}
                className="btn-3d flex-1 rounded-xl bg-indigo-600 px-3 py-1.5 text-center text-xs font-bold text-white"
              >
                Zone Editor
              </Link>
              <button
                onClick={() => testCamMut.mutate(cam.id)}
                className="btn-3d rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700"
              >
                Test
              </button>
              <button
                onClick={() => queueMut.mutate(cam.id)}
                className="btn-3d rounded-xl border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-bold text-amber-700"
              >
                Queue
              </button>
              <button
                onClick={() => safetyMut.mutate(cam.id)}
                className="btn-3d rounded-xl border border-fuchsia-200 bg-fuchsia-50 px-2.5 py-1.5 text-xs font-bold text-fuchsia-700"
              >
                PPE
              </button>
              <button
                onClick={() => coachMut.mutate(cam.id)}
                className="btn-3d rounded-xl border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-xs font-bold text-sky-700"
              >
                Coach
              </button>
              <button
                onClick={async () => {
                  try {
                    const info = await api.cameraStreamUrl(cam.id);
                    setLiveStream(info);
                  } catch (err) {
                    setActionMsg(`Live Preview: ${err.message}`);
                  }
                }}
                className="btn-3d rounded-xl border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-bold text-emerald-700"
              >
                Live
              </button>
              <button
                onClick={() => {
                  if (window.confirm(`Delete ${cam.name}?`)) deleteCamMut.mutate(cam.id);
                }}
                className="btn-3d rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-bold text-rose-600"
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
