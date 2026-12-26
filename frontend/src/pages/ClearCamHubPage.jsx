import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";

const TABS = [
  { id: "timeline", label: "24×7 Timeline & Visual Search" },
  { id: "e2ee", label: "Clip encryption & edge bridge" },
  { id: "floorplan", label: "2D Floorplan & Cross-Cam Path" },
  { id: "enterprise", label: "Web Push & Emergency Share" },
];

export default function ClearCamHubPage() {
  const [tab, setTab] = useState("timeline");
  const [searchQuery, setSearchQuery] = useState("person near cash counter");
  const [searchResults, setSearchResults] = useState(null);
  const [msg, setMsg] = useState("");
  const [shareUrl, setShareUrl] = useState("");
  const [shareCamId, setShareCamId] = useState("");

  const { data: timeline } = useQuery({ queryKey: ["cc-timeline"], queryFn: () => api.clearcamTimeline(24) });
  const { data: floorplan, refetch: refetchFp } = useQuery({ queryKey: ["cc-floorplan"], queryFn: api.clearcamFloorplan });
  const { data: crossPath } = useQuery({ queryKey: ["cc-crosspath"], queryFn: api.clearcamCrossPath });
  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });

  async function handlePinClick(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Number(((e.clientX - rect.left) / rect.width).toFixed(2));
    const y = Number(((e.clientY - rect.top) / rect.height).toFixed(2));
    const existing = floorplan?.pins || [];
    const nextPins = [...existing, { camera_id: existing.length + 1, label: `Cam #${existing.length + 1}`, x, y }];
    await api.clearcamSaveFloorplan({ name: floorplan?.name || "Main Floorplan", pins: nextPins });
    refetchFp();
    setMsg(`Pinned Cam #${existing.length + 1} at (${x}, ${y}) on floorplan.`);
  }

  return (
    <div className="space-y-6">
      <div className="overflow-hidden rounded-card border border-indigo-200/80 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-2.5 lg:col-span-8">
            <span className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-xs font-bold text-indigo-700">
              ClearCam NVR hub
            </span>
            <h2 className="text-2xl font-bold text-slate-900 sm:text-3xl">
              Unified AI NVR, Visual Search &amp; Floorplan Command
            </h2>
            <p className="text-sm text-slate-600">
              Hourly event timeline, search over recorded events, encrypted storage for bridge clips, browser alerts, a floor plan and emergency share links.
            </p>
          </div>
          <div className="lg:col-span-4">
            <img src="/images/hero-vision.jpg" alt="ClearCam NVR Hub" className="aspect-video w-full rounded-card object-cover shadow-sm" />
          </div>
        </div>
      </div>


      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`rounded-control px-4 py-2 text-xs font-bold ${
              tab === t.id
                ? "bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 text-white shadow-md"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-indigo-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {msg && (
        <div className="rounded-card border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-bold text-indigo-900 break-all">
          {msg}
        </div>
      )}

      {tab === "timeline" && (
        <div className="space-y-5">
          <div className="rounded-card border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-bold text-slate-900">Sonata-Style Visual &amp; Semantic Clip Search</h3>
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="flex-1 rounded-control border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium"
                placeholder="Search footage (e.g. person near counter, fire, forklift)..."
              />
              <button
                onClick={async () => {
                  const res = await api.clearcamVisualSearch(searchQuery);
                  setSearchResults(res);
                  setMsg(`Visual search (${res.mode}) found ${res.results.length} matching events.`);
                }}
                className="rounded-control bg-indigo-600 px-4 py-2 text-xs font-bold text-white"
              >
                Search Footage
              </button>
            </div>
            {searchResults && (
              <p className="text-xs font-semibold text-slate-600">
                Mode: {searchResults.mode} · Matches: {searchResults.results.length}
              </p>
            )}
          </div>

          <div className="rounded-card border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-bold text-slate-900">
              24-Hour NVR Event Timeline ({timeline?.total_events ?? 0} total events)
            </h3>
            <div className="grid grid-cols-12 gap-1.5 sm:grid-cols-24">
              {(timeline?.slots || []).map((slot, idx) => (
                <div
                  key={idx}
                  title={`${slot.hour_utc}: ${slot.count} events`}
                  className={`h-10 rounded-lg transition hover:scale-105 ${
                    slot.high_severity > 0
                      ? "bg-rose-500"
                      : slot.count > 0
                      ? "bg-indigo-500"
                      : "bg-slate-200"
                  }`}
                />
              ))}
            </div>
          </div>
        </div>
      )}

      {tab === "e2ee" && (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-card border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-bold text-slate-900">Encrypted clip storage (server key)</h3>
            <p className="text-xs text-slate-600">
              Clips and snapshots sent through <code>/api/edge/clearcam-ingest</code> are encrypted at rest with this server's key.
              This is not end-to-end encryption: the server can decrypt them. Clips from CamTrack's own agent are not encrypted yet.
            </p>
            <button
              onClick={async () => {
                const res = await api.clearcamEncryptionTest();
                setMsg(`Encryption round-trip with the server key: ${res.roundtrip_ok ? "OK" : "FAILED"}`);
              }}
              className="rounded-control bg-emerald-700 px-4 py-2 text-xs font-bold text-white"
            >
              Test encryption round-trip
            </button>
          </div>
          <div className="rounded-card border border-slate-200 p-5 space-y-2">
            <h3 className="text-base font-bold text-slate-900">ClearCam / Frigate / Viseron Edge Bridge</h3>
            <p className="text-xs text-slate-600">
              Point external edge nodes to <code>POST /api/edge/clearcam-ingest</code> with your <code>X-API-Key</code> header.
            </p>
          </div>
        </div>
      )}

      {tab === "floorplan" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="rounded-card border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-bold text-slate-900">Interactive 2D Floorplan (Click to Pin Camera)</h3>
            <div onClick={handlePinClick} className="relative cursor-crosshair overflow-hidden rounded-card border border-indigo-200">
              <img src={floorplan?.image_url || "/images/hero-vision.jpg"} alt="Floorplan" className="aspect-video w-full object-cover opacity-85" />
              {(floorplan?.pins || []).map((pin, idx) => (
                <div
                  key={idx}
                  style={{ left: `${pin.x * 100}%`, top: `${pin.y * 100}%` }}
                  className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full bg-indigo-600 px-2 py-0.5 text-xs font-bold text-white shadow-sm ring-2 ring-white"
                >
                  {pin.label}
                </div>
              ))}
            </div>
          </div>
          <div className="rounded-card border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-bold text-slate-900">
              Cross-Camera Path ({crossPath?.cameras_traversed ?? 0} cameras traversed)
            </h3>
            <div className="space-y-2">
              {(crossPath?.hops || []).length === 0 ? (
                <p className="text-xs text-slate-600">No cross-camera events recorded yet.</p>
              ) : (
                crossPath.hops.map((h) => (
                  <div key={h.step} className="rounded-control border border-slate-200 bg-white px-3 py-2 text-xs font-semibold">
                    Step {h.step}: {h.camera_name} · {h.event_type}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "enterprise" && (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-card border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-bold text-slate-900">Web Push (VAPID)</h4>
            <p className="text-xs text-slate-600">Build a test push payload and count this account's browser subscriptions.</p>
            <button
              onClick={async () => {
                try {
                  const r = await api.clearcamPushTest();
                  setMsg(`Web Push payload ready: "${r.notification.title}" (${r.subscribers} subscriber(s))`);
                } catch (err) {
                  setMsg(`Web Push test failed: ${err.message}`);
                }
              }}
              className="w-full rounded-control bg-violet-600 py-2 text-xs font-bold text-white"
            >
              Test Web Push
            </button>
          </div>
          <div className="rounded-card border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-bold text-slate-900">Emergency Share</h4>
            <p className="text-xs text-slate-600">Signed 30-minute view-only link to one camera, for first responders.</p>
            <select
              value={shareCamId}
              onChange={(e) => setShareCamId(e.target.value)}
              className="w-full rounded-control border border-slate-200 bg-white px-3 py-2 text-xs"
            >
              <option value="">Choose a camera…</option>
              {(camsData?.cameras || []).map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
            <button
              disabled={!shareCamId}
              onClick={async () => {
                try {
                  const r = await api.clearcamEmergencyShare(Number(shareCamId), 30);
                  setShareUrl(r.share_url);
                  setMsg(`Emergency share link created (30 min): ${r.share_url}`);
                } catch (err) {
                  setMsg(`Could not create link: ${err.message}`);
                }
              }}
              className="w-full rounded-control bg-rose-600 py-2 text-xs font-bold text-white disabled:opacity-50"
            >
              Generate Share Link
            </button>
            {shareUrl && <p className="truncate text-xs font-mono text-rose-700">{shareUrl}</p>}
          </div>
        </div>
      )}
    </div>
  );
}
