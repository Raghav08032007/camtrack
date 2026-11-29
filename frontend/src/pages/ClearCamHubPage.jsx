import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

const TABS = [
  { id: "timeline", label: "24×7 Timeline & Visual Search" },
  { id: "e2ee", label: "E2EE Vault & Edge Bridge" },
  { id: "floorplan", label: "2D Floorplan & Cross-Cam Path" },
  { id: "enterprise", label: "VLM Push, Staff Filter & Emergency Share" },
];

export default function ClearCamHubPage() {
  const [tab, setTab] = useState("timeline");
  const [searchQuery, setSearchQuery] = useState("person near cash counter");
  const [searchResults, setSearchResults] = useState(null);
  const [msg, setMsg] = useState("");
  const [shareUrl, setShareUrl] = useState("");
  const [ownerReq, setOwnerReq] = useState("Monitor cash counter staff, customers, bags & safety");
  const [ptaResult, setPtaResult] = useState(null);

  const { data: timeline } = useQuery({ queryKey: ["cc-timeline"], queryFn: () => api.clearcamTimeline(24) });
  const { data: floorplan, refetch: refetchFp } = useQuery({ queryKey: ["cc-floorplan"], queryFn: api.clearcamFloorplan });
  const { data: crossPath } = useQuery({ queryKey: ["cc-crosspath"], queryFn: api.clearcamCrossPath });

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
      <div className="glass-panel card-3d overflow-hidden rounded-3xl border border-indigo-200/80 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-2.5 lg:col-span-8">
            <span className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-indigo-700">
              ClearCam × CamTrack Enterprise NVR Hub (Phases 1–6)
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">
              Unified AI NVR, Visual Search &amp; Floorplan Command
            </h2>
            <p className="text-sm text-slate-600">
              24×7 hourly timeline, Sonata-style visual search, E2EE clip vault, VAPID Web Push, 2D floorplan tracking, and 1-click Emergency Responder links.
            </p>
          </div>
          <div className="lg:col-span-4">
            <img src="/images/hero-vision.jpg" alt="ClearCam NVR Hub" className="aspect-video w-full rounded-2xl object-cover shadow-lg" />
          </div>
        </div>
      </div>

      <MarqueeTicker
        tone="violet"
        items={[
          "CLEARCAM / FRIGATE / VISERON EDGE BRIDGE",
          "FERNET E2EE CLIP VAULT",
          "SONATA-STYLE VISUAL SEARCH",
          "24x7 NVR TIMELINE & FLOORPLAN",
          "1-CLICK EMERGENCY RESPONDER SHARE",
        ]}
      />

      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`btn-3d rounded-xl px-4 py-2 text-xs font-extrabold ${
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
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-bold text-indigo-900 break-all">
          {msg}
        </div>
      )}

      {tab === "timeline" && (
        <div className="space-y-5">
          <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900">Sonata-Style Visual &amp; Semantic Clip Search</h3>
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium"
                placeholder="Search footage (e.g. person near counter, fire, forklift)..."
              />
              <button
                onClick={async () => {
                  const res = await api.clearcamVisualSearch(searchQuery);
                  setSearchResults(res);
                  setMsg(`Visual search (${res.mode}) found ${res.results.length} matching events.`);
                }}
                className="btn-3d rounded-xl bg-indigo-600 px-4 py-2 text-xs font-extrabold text-white"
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

          <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900">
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
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900">End-to-End Encrypted Clip Vault</h3>
            <p className="text-xs text-slate-600">
              Clips and snapshots ingested via <code>/api/edge/clearcam-ingest</code> are encrypted at rest with per-deployment Fernet AES keys.
            </p>
            <button
              onClick={async () => {
                const res = await api.clearcamE2eeTest();
                setMsg(`E2EE Vault Roundtrip: verified=${res.e2ee_verified} (${res.storage_key})`);
              }}
              className="btn-3d rounded-xl bg-emerald-600 px-4 py-2 text-xs font-extrabold text-white"
            >
              Verify E2EE Encryption
            </button>
          </div>
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-5 space-y-2">
            <h3 className="text-base font-extrabold text-slate-900">ClearCam / Frigate / Viseron Edge Bridge</h3>
            <p className="text-xs text-slate-600">
              Point external edge nodes to <code>POST /api/edge/clearcam-ingest</code> with your <code>X-API-Key</code> header.
            </p>
          </div>
        </div>
      )}

      {tab === "floorplan" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900">Interactive 2D Floorplan (Click to Pin Camera)</h3>
            <div onClick={handlePinClick} className="relative cursor-crosshair overflow-hidden rounded-2xl border border-indigo-200">
              <img src={floorplan?.image_url || "/images/hero-vision.jpg"} alt="Floorplan" className="aspect-video w-full object-cover opacity-85" />
              {(floorplan?.pins || []).map((pin, idx) => (
                <div
                  key={idx}
                  style={{ left: `${pin.x * 100}%`, top: `${pin.y * 100}%` }}
                  className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-extrabold text-white shadow-lg ring-2 ring-white"
                >
                  {pin.label}
                </div>
              ))}
            </div>
          </div>
          <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900">
              Cross-Camera Path ({crossPath?.cameras_traversed ?? 0} cameras traversed)
            </h3>
            <div className="space-y-2">
              {(crossPath?.hops || []).length === 0 ? (
                <p className="text-xs text-slate-500">No cross-camera events recorded yet.</p>
              ) : (
                crossPath.hops.map((h) => (
                  <div key={h.step} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold">
                    Step {h.step}: {h.camera_name} · {h.event_type}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "enterprise" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-extrabold text-slate-900">VLM Alert Summary</h4>
            <p className="text-xs text-slate-500">Auto-summarize alerts with Gemini / deterministic fallback.</p>
            <button
              onClick={async () => {
                const r = await api.clearcamVlmSummarize("intrusion", "Main Gate");
                setMsg(`VLM Summary (${r.provider}): ${r.summary}`);
              }}
              className="btn-3d w-full rounded-xl bg-indigo-600 py-2 text-xs font-extrabold text-white"
            >
              Run VLM Summary
            </button>
          </div>
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-extrabold text-slate-900">Web Push (VAPID)</h4>
            <p className="text-xs text-slate-500">Test mobile/desktop PWA push payload.</p>
            <button
              onClick={async () => {
                const r = await api.clearcamPushTest();
                setMsg(`Web Push Ready: "${r.notification.title}" (${r.subscribers} subscribers)`);
              }}
              className="btn-3d w-full rounded-xl bg-violet-600 py-2 text-xs font-extrabold text-white"
            >
              Test Web Push
            </button>
          </div>
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-extrabold text-slate-900">Unmanned Desk &amp; Staff Filter</h4>
            <p className="text-xs text-slate-500">Check counter absence &amp; staff uniform exclusion.</p>
            <button
              onClick={async () => {
                const u = await api.clearcamUnmannedDesk(0, 12);
                const s = await api.clearcamStaffFilter();
                setMsg(`Unmanned Alert=${u.alert} (${u.absent_minutes}m) | Staff Excluded=${s.staff_count}, Customers=${s.customer_count}`);
              }}
              className="btn-3d w-full rounded-xl bg-amber-600 py-2 text-xs font-extrabold text-white"
            >
              Run Store Checks
            </button>
          </div>
          <div className="glass-panel card-3d rounded-2xl border border-slate-200 p-4 space-y-3">
            <h4 className="text-sm font-extrabold text-slate-900">1-Click Emergency Share</h4>
            <p className="text-xs text-slate-500">Signed 30-minute view-only link for first responders.</p>
            <button
              onClick={async () => {
                const r = await api.clearcamEmergencyShare(1, 30);
                setShareUrl(r.share_url);
                setMsg(`Emergency Share Link Created (30m TTL): ${r.share_url}`);
              }}
              className="btn-3d w-full rounded-xl bg-rose-600 py-2 text-xs font-extrabold text-white"
            >
              Generate Share Link
            </button>
            {shareUrl && <p className="truncate text-[10px] font-mono text-rose-700">{shareUrl}</p>}
          </div>

          <div className="glass-panel card-3d rounded-2xl border border-indigo-200 p-4 space-y-3 sm:col-span-2 lg:col-span-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-sm font-extrabold text-slate-900">People + Things + Actions &rarr; Owner Requirement Report</h4>
                <p className="text-xs text-slate-500">
                  Evaluates People, Objects/OCR/Spills, and Actions against your custom business requirement (powered by Gemini / local edge).
                </p>
              </div>
              <button
                onClick={async () => {
                  const res = await api.ptaAnalyze({
                    business_type: "retail",
                    owner_requirement: ownerReq,
                    detections: [
                      { label: "person", confidence: 0.94 },
                      { label: "backpack", confidence: 0.86 },
                    ],
                    actions: ["hand_reach_cash_drawer"],
                    language: "en",
                    use_gemini: true,
                  });
                  setPtaResult(res);
                  setMsg(`Owner Report (${res.provider}): ${res.owner_report}`);
                }}
                className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 px-4 py-2 text-xs font-extrabold text-white"
              >
                Generate Owner Report
              </button>
            </div>
            <input
              type="text"
              value={ownerReq}
              onChange={(e) => setOwnerReq(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium"
              placeholder="Enter business owner requirement..."
            />
            {ptaResult && (
              <div className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-3 text-xs text-slate-800 space-y-1">
                <p className="font-extrabold text-indigo-800">
                  People: {ptaResult.pta?.people_count} · Things: {ptaResult.pta?.things_count} · Actions: {(ptaResult.pta?.actions || []).join(", ")}
                </p>
                <p>{ptaResult.owner_report}</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
