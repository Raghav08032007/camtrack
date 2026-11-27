import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

const SECTORS = [
  { id: "clinic", label: "Clinics & Hospitals" },
  { id: "school", label: "Schools & Hostels" },
  { id: "society", label: "Residential Societies" },
  { id: "petrol_pump", label: "Petrol Pumps" },
  { id: "salon_gym", label: "Salons & Gyms" },
  { id: "hotel", label: "Hotels & Guesthouses" },
];

export default function ServicesCockpitPage() {
  const [sector, setSector] = useState("clinic");
  const [lang, setLang] = useState("en");
  const [msg, setMsg] = useState("");

  const { data: cockpit, refetch } = useQuery({
    queryKey: ["services-cockpit", sector, lang],
    queryFn: () => api.servicesCommandCenter(sector, lang),
  });

  return (
    <div className="space-y-6 animate-slide-up">
      <div className="glass-panel card-3d overflow-hidden rounded-3xl border border-violet-200/70 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-violet-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-violet-700">
              Business 4 · Services, Campus &amp; Mobility AI
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">Services, Campus &amp; Mobility Cockpit</h2>
            <p className="text-sm text-slate-500">
              Dedicated AI checks for Clinics, Schools, Societies, Petrol Pumps, Salons/Gyms &amp; Hotels.
            </p>
            <div className="flex flex-wrap gap-2">
              <select
                value={sector}
                onChange={(e) => setSector(e.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
              >
                {SECTORS.map((s) => (
                  <option key={s.id} value={s.id}>{s.label}</option>
                ))}
              </select>
              <select
                value={lang}
                onChange={(e) => setLang(e.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700"
              >
                <option value="en">EN</option>
                <option value="ta">TA</option>
                <option value="hi">HI</option>
              </select>
            </div>
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-2xl border border-violet-100 shadow-lg">
              <img
                src="/images/services-3d.jpg"
                alt="3D Services & Smart Campus AI Twin"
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

      <MarqueeTicker
        tone="violet"
        items={[
          "CLINIC PRIVACY BLUR & TRIAGE QUEUE",
          "SCHOOL CURFEW & BUS BOARDING",
          "SOCIETY TAILGATING & ALPR",
          "PETROL PUMP DRIVE-OFF & FIRE GUARD",
          "SALON / GYM OCCUPANCY & HOTEL VALET",
        ]}
      />

      {/* Upright Multi-Sector Command Twin */}
      <div className="iso-stage">
        <div className="iso-board rounded-3xl border border-indigo-200/70 bg-gradient-to-br from-indigo-950 via-slate-900 to-fuchsia-950 p-6 text-white">
          <p className="text-xs font-bold uppercase tracking-wider text-indigo-300">Multi-Vertical Live Twin</p>
          <h3 className="mt-1 text-lg font-extrabold">{cockpit?.summary || "Loading sector status..."}</h3>
          <div className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <button
              onClick={async () => {
                const r = await api.servicesClinicCheck();
                setMsg(`Clinic Wait: ${r.avg_wait_minutes}m · Privacy Blur: ${r.privacy_blur_enforced ? "ON" : "OFF"}`);
                refetch();
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-cyan-200">Clinic Wait</p>
              <p className="mt-1 text-xs font-semibold">Check Queue &amp; Rx</p>
            </button>
            <button
              onClick={async () => {
                const r = await api.servicesSchoolCheck();
                setMsg(`School Gate: Curfew Alert=${r.curfew_alert} · Minors Blur=${r.minors_blur_active}`);
                refetch();
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-amber-200">School Curfew</p>
              <p className="mt-1 text-xs font-semibold">Gate &amp; Blur</p>
            </button>
            <button
              onClick={async () => {
                const r = await api.servicesSocietyCheck();
                setMsg(`Society Gate: ${r.tailgating_count} tailgating · ${r.no_parking_violations} no-parking`);
                refetch();
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-emerald-200">Society Gate</p>
              <p className="mt-1 text-xs font-semibold">Tailgating &amp; ALPR</p>
            </button>
            <button
              onClick={async () => {
                const r = await api.servicesPetrolCheck();
                setMsg(`Petrol Pump: Drive-Off=${r.drive_off_theft} · Fire Risk=${r.forecourt_fire_risk}`);
                refetch();
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-rose-200">Petrol Pump</p>
              <p className="mt-1 text-xs font-semibold">Drive-Off &amp; Fire</p>
            </button>
            <button
              onClick={async () => {
                const r = await api.servicesSalonEmptyMap();
                setMsg(`Salon/Gym: ${r.offer_suggestion}`);
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-fuchsia-200">Salon / Gym</p>
              <p className="mt-1 text-xs font-semibold">Empty-Hour Offers</p>
            </button>
            <button
              onClick={async () => {
                const r = await api.servicesHotelCheck();
                setMsg(`Hotel Lobby: Slow Check-in=${r.slow_checkin} · Fire Exit Blocked=${r.fire_exit_blocked}`);
                refetch();
              }}
              className="iso-tile rounded-2xl border border-white/15 bg-white/10 p-3 text-left"
            >
              <p className="text-[11px] font-bold text-indigo-200">Hotel Lobby</p>
              <p className="mt-1 text-xs font-semibold">Check-In &amp; Exits</p>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
