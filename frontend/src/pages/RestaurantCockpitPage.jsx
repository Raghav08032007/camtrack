import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

export default function RestaurantCockpitPage() {
  const [msg, setMsg] = useState("");
  const [orderId, setOrderId] = useState("SWG-9042");
  const [lang, setLang] = useState("en");

  const { data: cockpit, refetch } = useQuery({
    queryKey: ["restaurant-cockpit", lang],
    queryFn: () => api.restaurantCommandCenter(lang),
  });
  const { data: fssai, refetch: refetchFssai } = useQuery({
    queryKey: ["fssai-audit"],
    queryFn: api.fssaiAudit,
  });
  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const cameras = camsData?.cameras || [];

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="glass-panel card-3d overflow-hidden rounded-3xl border border-amber-200/70 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-amber-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-amber-700">
              Business 2 · Restaurant &amp; Cloud Kitchen AI
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">Restaurant &amp; Cloud Kitchen Cockpit</h2>
            <p className="text-sm text-slate-500">
              Rider handover SLA, kitchen hygiene SOP, packing-station proof, table turnover &amp; waste alerts.
            </p>
            <select
              value={lang}
              onChange={(e) => setLang(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
            >
              <option value="en">English Summary</option>
              <option value="ta">தமிழ் (Tamil)</option>
              <option value="hi">हिन्दी (Hindi)</option>
            </select>
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-2xl border border-amber-100 shadow-lg">
              <img
                src="/images/restaurant-3d.jpg"
                alt="3D Kitchen & Packing AI Twin"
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

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-indigo-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-indigo-500 to-violet-500" />
          <p className="text-xs font-bold text-slate-500">Packing Proofs (24h)</p>
          <p className="mt-1 text-3xl font-extrabold text-indigo-700">{cockpit?.packing_proofs ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Dispute-proof Swiggy/Zomato clips</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-amber-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-amber-400 to-orange-500" />
          <p className="text-xs font-bold text-slate-500">Petpooja / POS Voids</p>
          <p className="mt-1 text-3xl font-extrabold text-amber-600">{cockpit?.pos_exceptions_count ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">₹{cockpit?.pos_exceptions_rupees ?? 0} flagged</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-rose-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-rose-400 to-pink-500" />
          <p className="text-xs font-bold text-slate-500">Slow Table Resets</p>
          <p className="mt-1 text-3xl font-extrabold text-rose-600">{cockpit?.slow_table_resets ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Waste alerts: {cockpit?.waste_alerts ?? 0}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-emerald-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-emerald-400 to-teal-500" />
          <p className="text-xs font-bold text-slate-500">Cameras Online</p>
          <p className="mt-1 text-3xl font-extrabold text-emerald-600">
            {cockpit?.cameras_online ?? 0}/{cockpit?.cameras_total ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">Fire alerts: {cockpit?.fire_alerts ?? 0}</p>
        </div>
      </div>

      <MarqueeTicker
        tone="amber"
        items={[
          "SWIGGY & ZOMATO PACKING PROOF",
          "FSSAI HYGIENE & HAIRNET CHECK",
          "PETPOOJA POS VOID GUARD",
          "RIDER HANDOVER SLA TRACKER",
          "COLD STORAGE & FIRE SAFETY",
        ]}
      />

      {/* WhatsApp Summary Card & FSSAI Audit */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">Daily WhatsApp Summary Card</h3>
          <pre className="whitespace-pre-wrap rounded-xl bg-slate-900 p-4 text-xs font-medium text-emerald-300">
            {cockpit?.whatsapp_summary || "Loading summary..."}
          </pre>
        </div>
        <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">FSSAI Food-Safety Audit</h3>
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${fssai?.verdict === "PASS" ? "bg-emerald-100 text-emerald-700" : "bg-rose-100 text-rose-700"}`}>
              {fssai?.verdict || "PASS"} ({fssai?.fssai_compliance_score ?? 100}%)
            </span>
          </div>
          <p className="text-xs text-slate-600">
            Waste Alerts: {fssai?.checks?.waste_zone_alerts ?? 0} · Cold-Storage Alerts: {fssai?.checks?.cold_storage_alerts ?? 0} · Packing Proofs: {fssai?.checks?.packing_proofs_logged ?? 0}
          </p>
        </div>
      </div>

      {/* Per-Camera Kitchen & Packing Checks */}
      <div className="glass-panel rounded-2xl border border-slate-200 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-600">
            Kitchen, Floor &amp; Packing Checks ({cameras.length} Cameras)
          </h3>
          <input
            type="text"
            value={orderId}
            onChange={(e) => setOrderId(e.target.value)}
            placeholder="Order ID (e.g. SWG-9042)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs"
          />
        </div>
        <div className="space-y-2">
          {cameras.slice(0, 6).map((cam) => (
            <div key={cam.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50/70 p-2.5">
              <span className="text-xs font-bold text-slate-800">{cam.name}</span>
              <div className="flex flex-wrap gap-1.5">
                <button
                  onClick={async () => {
                    const r = await api.kitchenCheck(cam.id, true);
                    setMsg(`${cam.name} Hygiene: ${r.kitchen_hygiene.hygiene_score}/100 · Rider SLA breaches: ${r.rider_handover.sla_breaches}`);
                    refetch();
                  }}
                  className="rounded-lg bg-indigo-100 px-2.5 py-1 text-[11px] font-bold text-indigo-800"
                >
                  Hygiene &amp; Rider
                </button>
                <button
                  onClick={async () => {
                    const r = await api.tableTurnaround(cam.id);
                    setMsg(`${cam.name} Turnover: ${r.turnover_per_hour}/hr · Slow resets: ${r.slow_resets}`);
                    refetch();
                  }}
                  className="rounded-lg bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-800"
                >
                  Table Turnover
                </button>
                <button
                  onClick={async () => {
                    const r = await api.wasteMonitor(cam.id, true);
                    setMsg(`${cam.name} Waste: ${r.waste_overflow ? "OVERFLOW ALERT" : "Clear"}`);
                    refetch();
                  }}
                  className="rounded-lg bg-rose-100 px-2.5 py-1 text-[11px] font-bold text-rose-800"
                >
                  Waste Bin
                </button>
                <button
                  onClick={async () => {
                    const r = await api.packingProof(cam.id, orderId);
                    setMsg(`Packing Proof logged for ${r.order_id} (Event #${r.event_id})`);
                    refetch();
                    refetchFssai();
                  }}
                  className="rounded-lg bg-emerald-100 px-2.5 py-1 text-[11px] font-bold text-emerald-800"
                >
                  Log Packing Proof
                </button>
                <button
                  onClick={async () => {
                    const r = await api.rushHourCheck(cam.id, 10, 2);
                    setMsg(`${cam.name} Rush Hour: ${r.recommendation}`);
                    refetch();
                  }}
                  className="rounded-lg bg-violet-100 px-2.5 py-1 text-[11px] font-bold text-violet-800"
                >
                  Rush Hour
                </button>
                <button
                  onClick={async () => {
                    const r = await api.coldStorageCheck(cam.id, 150, false);
                    setMsg(`${cam.name} Cold Storage: ${r.alert_triggered ? r.reasons.join(", ") : "OK"}`);
                    refetch();
                    refetchFssai();
                  }}
                  className="rounded-lg bg-sky-100 px-2.5 py-1 text-[11px] font-bold text-sky-800"
                >
                  Cold Storage
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
