import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

export default function RetailCockpitPage() {
  const qc = useQueryClient();
  const [msg, setMsg] = useState("");
  const [nvrBrand, setNvrBrand] = useState("hikvision");
  const [nvrIp, setNvrIp] = useState("192.168.1.108");
  const [nvrUser, setNvrUser] = useState("admin");
  const [nvrPass, setNvrPass] = useState("");
  const [nvrChannels, setNvrChannels] = useState(4);

  const { data: cockpit, refetch } = useQuery({
    queryKey: ["retail-cockpit"],
    queryFn: api.retailCommandCenter,
  });
  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const { data: forecast } = useQuery({ queryKey: ["forecast"], queryFn: () => api.footfallForecast(7) });
  const { data: heatmap } = useQuery({ queryKey: ["heatmap"], queryFn: () => api.crowdHeatmap(24) });
  const { data: paths } = useQuery({ queryKey: ["visitor-paths"], queryFn: () => api.visitorPaths(24) });
  const [tallyXml, setTallyXml] = useState("");

  const nvrMut = useMutation({
    mutationFn: api.importNvrChannels,
    onSuccess: (res) => {
      setMsg(`Imported ${res.imported_count} NVR channels with default Retail Billing & Queue zones.`);
      qc.invalidateQueries({ queryKey: ["cameras"] });
      refetch();
    },
    onError: (e) => setMsg(`NVR Import Error: ${e.message}`),
  });

  const panicMut = useMutation({
    mutationFn: () => api.triggerPanic("Emergency Panic triggered from Retail Cockpit"),
    onSuccess: (res) => {
      setMsg(`PANIC ACTIVE: Case #${res.case.id} opened & logged.`);
      qc.invalidateQueries({ queryKey: ["events"] });
    },
  });

  const cameras = camsData?.cameras || [];

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="glass-panel card-3d overflow-hidden rounded-3xl border border-indigo-200/70 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-indigo-700">
              Business 1 · Retail &amp; Showroom AI
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">Retail Owner Cockpit</h2>
            <p className="text-sm text-slate-500">
              Morning money-leakage summary, 1-click NVR channel import, shelf restock &amp; shoplifting checks.
            </p>
            <button
              onClick={() => {
                if (window.confirm("Trigger Emergency Panic Mode & create High-Priority Case?")) panicMut.mutate();
              }}
              className="btn-3d rounded-xl bg-rose-600 px-4 py-2.5 text-xs font-extrabold text-white shadow-md hover:bg-rose-700"
            >
              🚨 One-Tap Panic Mode
            </button>
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-2xl border border-indigo-100 shadow-lg">
              <img
                src="/images/retail-3d.jpg"
                alt="3D Retail AI Store Twin"
                className="aspect-video w-full object-cover transition duration-700 hover:scale-105"
              />
            </div>
          </div>
        </div>
      </div>

      {msg && (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs font-bold text-indigo-800">
          {msg}
        </div>
      )}

      {/* Top KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-indigo-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-indigo-500 to-violet-500" />
          <p className="text-xs font-bold text-slate-500">Money-Leakage Score</p>
          <p className="mt-1 text-3xl font-extrabold text-indigo-700">{cockpit?.money_leakage_score ?? 0} / 100</p>
          <p className="mt-1 text-xs text-slate-500">Est. ₹{cockpit?.estimated_total_leak_rupees ?? 0} at risk (24h)</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-amber-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-amber-400 to-orange-500" />
          <p className="text-xs font-bold text-slate-500">POS Exceptions (24h)</p>
          <p className="mt-1 text-3xl font-extrabold text-amber-600">{cockpit?.pos_exceptions_count ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">₹{cockpit?.pos_exceptions_rupees ?? 0} voids/discounts</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-rose-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-rose-400 to-pink-500" />
          <p className="text-xs font-bold text-slate-500">Queue Walk-Aways</p>
          <p className="mt-1 text-3xl font-extrabold text-rose-600">{cockpit?.queue_walkaways ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Concealment alerts: {cockpit?.concealment_alerts ?? 0}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-emerald-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-emerald-400 to-teal-500" />
          <p className="text-xs font-bold text-slate-500">Shelf Restock Alerts</p>
          <p className="mt-1 text-3xl font-extrabold text-emerald-600">{cockpit?.shelf_restock_alerts ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Cameras online: {cockpit?.cameras_online ?? 0}/{cockpit?.cameras_total ?? 0}</p>
        </div>
      </div>

      <MarqueeTicker
        tone="indigo"
        items={[
          "POS VOID & SWEETHEARTING GUARD",
          "SHELF GAP & RESTOCK DETECTOR",
          "CONCEALMENT & BOB CHECK",
          "TALLY XML SYNC READY",
          "1-CLICK NVR CHANNEL IMPORT",
        ]}
      />

      {/* Recommended Actions */}
      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
        <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">What To Do Today</h3>
        <ul className="space-y-1.5 text-sm font-semibold text-slate-800">
          {(cockpit?.recommended_actions || []).map((a, i) => (
            <li key={i} className="flex items-start gap-2">
              <span className="text-indigo-600">•</span>
              <span>{a}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* 1-Click NVR Channel Importer */}
      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
        <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">
          1-Click NVR / DVR Multi-Channel Importer
        </h3>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            nvrMut.mutate({
              preset_id: nvrBrand,
              ip: nvrIp,
              user: nvrUser,
              password: nvrPass,
              channels: Number(nvrChannels),
              seed_retail_zones: true,
            });
          }}
          className="grid gap-3 sm:grid-cols-6"
        >
          <select
            value={nvrBrand}
            onChange={(e) => setNvrBrand(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs sm:col-span-2"
          >
            <option value="hikvision">Hikvision NVR</option>
            <option value="cpplus_dahua">CP Plus / Dahua DVR &amp; NVR</option>
          </select>
          <input
            type="text"
            value={nvrIp}
            onChange={(e) => setNvrIp(e.target.value)}
            placeholder="NVR IP"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={nvrUser}
            onChange={(e) => setNvrUser(e.target.value)}
            placeholder="Username"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="password"
            value={nvrPass}
            onChange={(e) => setNvrPass(e.target.value)}
            placeholder="Password"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <div className="flex gap-2">
            <input
              type="number"
              min={1}
              max={16}
              value={nvrChannels}
              onChange={(e) => setNvrChannels(e.target.value)}
              className="w-16 rounded-xl border border-slate-200 bg-slate-50 px-2 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={nvrMut.isPending}
              className="btn-3d flex-1 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-bold text-white"
            >
              {nvrMut.isPending ? "Importing..." : "Import"}
            </button>
          </div>
        </form>
      </div>

      {/* Per-Camera Retail AI Checks + 7-Day Forecast */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">
            Quick Retail AI Checks ({cameras.length} Cameras)
          </h3>
          <div className="space-y-2">
            {cameras.slice(0, 6).map((cam) => (
              <div key={cam.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50/70 p-2.5">
                <span className="text-xs font-bold text-slate-800">{cam.name}</span>
                <div className="flex gap-1.5">
                  <button
                    onClick={async () => {
                      const r = await api.queueCheck(cam.id, true);
                      setMsg(`${cam.name} Queue: ${r.queue_metrics.walkaway_count} walk-away(s), ₹${r.queue_metrics.estimated_lost_rupees}`);
                      refetch();
                    }}
                    className="rounded-lg bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-800"
                  >
                    Queue
                  </button>
                  <button
                    onClick={async () => {
                      const r = await api.concealmentCheck(cam.id, true);
                      setMsg(`${cam.name} Concealment: ${r.concealment_detected ? "SUSPECT FLAGGED" : "Clear"}`);
                      refetch();
                    }}
                    className="rounded-lg bg-rose-100 px-2.5 py-1 text-[11px] font-bold text-rose-800"
                  >
                    Concealment
                  </button>
                  <button
                    onClick={async () => {
                      const r = await api.shelfGapCheck(cam.id, true);
                      setMsg(`${cam.name} Shelf: ${r.empty_slots_pct}% empty (${r.restock_needed ? "Restock needed" : "OK"})`);
                      refetch();
                    }}
                    className="rounded-lg bg-emerald-100 px-2.5 py-1 text-[11px] font-bold text-emerald-800"
                  >
                    Shelf Gap
                  </button>
                  <button
                    onClick={async () => {
                      const r = await api.cashDrawerCheck(cam.id, true, false);
                      setMsg(`${cam.name} Cash Drawer: ${r.alert_triggered ? `NO-BILL OPEN FLAGGED (₹${r.estimated_rupees_at_risk})` : "OK"}`);
                      refetch();
                    }}
                    className="rounded-lg bg-indigo-100 px-2.5 py-1 text-[11px] font-bold text-indigo-800"
                  >
                    Cash Drawer
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">
            7-Day Footfall Forecast ({forecast?.trend || "stable"})
          </h3>
          <p className="text-xs text-slate-500">{forecast?.confidence_note}</p>
          <div className="grid grid-cols-7 gap-2 pt-2">
            {(forecast?.forecast || [0, 0, 0, 0, 0, 0, 0]).map((val, idx) => (
              <div key={idx} className="rounded-xl bg-indigo-50 p-2 text-center">
                <p className="text-[10px] font-bold text-indigo-500">D+{idx + 1}</p>
                <p className="mt-1 text-sm font-extrabold text-indigo-900">{val}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Heat Map, Visitor Paths & Tally XML Sync */}
      <div className="grid gap-5 lg:grid-cols-3">
        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Crowd Heat Map (24h)</h3>
          {heatmap?.heatmap_png_b64 ? (
            <img
              src={`data:image/png;base64,${heatmap.heatmap_png_b64}`}
              alt="Crowd Heat Map"
              className="h-36 w-full rounded-xl border border-slate-200 bg-slate-900 object-contain"
            />
          ) : (
            <p className="text-xs text-slate-500">No spatial detections recorded yet.</p>
          )}
          <p className="text-xs text-slate-500">Detections: {heatmap?.total_detections ?? 0}</p>
        </div>

        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Visitor Flow Paths</h3>
          {(paths?.sample_paths || []).length > 0 ? (
            <ul className="space-y-1 text-xs font-semibold text-slate-700">
              {paths.sample_paths.map((p, i) => (
                <li key={i} className="rounded-lg bg-slate-50 px-2.5 py-1.5">{p}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500">Multi-camera paths appear as customers move between cameras.</p>
          )}
        </div>

        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Tally Prime XML Import</h3>
          <textarea
            rows={3}
            value={tallyXml}
            onChange={(e) => setTallyXml(e.target.value)}
            placeholder="Paste Tally <ENVELOPE>...</ENVELOPE> XML"
            className="w-full rounded-xl border border-slate-200 bg-slate-50 p-2 font-mono text-[11px]"
          />
          <button
            onClick={async () => {
              if (!tallyXml.trim()) return;
              try {
                const res = await api.importTallyXml(tallyXml);
                setMsg(`Tally XML imported: ${res.imported_count} exception(s).`);
                setTallyXml("");
                refetch();
              } catch (e) {
                setMsg(`Tally Import Error: ${e.message}`);
              }
            }}
            className="btn-3d w-full rounded-xl bg-indigo-600 py-2 text-xs font-bold text-white"
          >
            Sync Tally Vouchers
          </button>
        </div>
      </div>
    </div>
  );
}
