import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api.js";
import LanguageSelector from "../components/LanguageSelector.jsx";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

const FARMING_TABS = [
  {
    id: "crop",
    label: "Crop & Perimeter (10)",
    items: [
      { title: "Wild Animal Intrusion", path: "crop/wild-animal", desc: "Boar, elephant & monkey deterrent", payload: { species: "wild_boar", count: 2, deterrent_triggered: true } },
      { title: "Stray Cattle Fence", path: "crop/stray-cattle", desc: "Fence breach & open gate timer", payload: { breach_count: 1, gate_open_minutes: 8 } },
      { title: "Night Crop Theft", path: "crop/theft-night", desc: "Off-hours sack & harvest watch", payload: { off_hours: true, unauthorized_persons: 1, sacks_moved: 3 } },
      { title: "Field Fire & Smoke", path: "crop/fire-smoke", desc: "Stubble & haystack early smoke", payload: { smoke_confidence: 0.88, zone: "Haystack Yard" } },
      { title: "Bird Flock Scare", path: "crop/bird-flock", desc: "Orchard & grain ultrasonic trigger", payload: { flock_size: 25, ultrasonic_scare_on: true } },
      { title: "Greenhouse Tear", path: "crop/greenhouse-tear", desc: "Polyhouse roof tear & door open", payload: { tear_detected: true, door_open_minutes: 14 } },
      { title: "Nursery Shading", path: "crop/nursery-shading", desc: "High-lux shade-net compliance", payload: { sun_lux_high: true, shade_net_deployed: false } },
      { title: "Orchard Frost Watch", path: "crop/orchard-frost", desc: "Night frost & fog threshold alert", payload: { ambient_temp_c: 3.2, fog_detected: true } },
      { title: "Boundary Gate Tamper", path: "crop/gate-tamper", desc: "Padlock tamper & unknown plate", payload: { tamper_detected: true, unknown_plate: "TN38XY9012" } },
      { title: "Solar Panel Guard", path: "crop/solar-watch", desc: "Solar array & inverter night watch", payload: { night_motion: true, inverter_door_open: false } },
    ],
  },
  {
    id: "livestock",
    label: "Livestock & Dairy (10)",
    items: [
      { title: "Cattle Headcount", path: "livestock/cattle-headcount", desc: "Expected vs detected herd count", payload: { expected: 42, detected: 40 } },
      { title: "Calving Distress", path: "livestock/calving-distress", desc: "Maternity pen lying & vet alert", payload: { lying_minutes: 95, restlessness_score: 0.82 } },
      { title: "Milking Hygiene SOP", path: "livestock/milking-hygiene", desc: "Udder wash & milker gloves check", payload: { udder_washed: true, gloves_worn: false } },
      { title: "Poultry Huddle Stress", path: "livestock/poultry-huddle", desc: "Broiler shed thermal huddling", payload: { cluster_density: 0.86, shed: "Broiler Shed 2" } },
      { title: "Feed & Water Trough", path: "livestock/feed-trough", desc: "Empty fodder & dry drinker alert", payload: { fill_pct: 12, waterer_dry: true } },
      { title: "Coop Predator Prowl", path: "livestock/predator-coop", desc: "Fox / stray dog near coop", payload: { predator_type: "stray_dog", night_detected: true } },
      { title: "Milk Can Tamper", path: "livestock/milk-can-tamper", desc: "Collection bay lid tamper check", payload: { lid_opened_unauthorized: true, bay: "Collection Bay A" } },
      { title: "Barn Ventilation Fan", path: "livestock/barn-fan", desc: "Exhaust fan stop & heat stress", payload: { fan_rpm_zero: true, shed_temp_c: 34.5 } },
      { title: "Downer Cow Alert", path: "livestock/immobility", desc: "Prolonged animal immobility", payload: { animal_id: "COW-14", immobile_minutes: 130 } },
      { title: "Egg Tray Count", path: "livestock/egg-count", desc: "Daily egg-tray dispatch match", payload: { counted_trays: 148, expected_trays: 150 } },
    ],
  },
  {
    id: "storage",
    label: "Storage & Irrigation (10)",
    items: [
      { title: "Cold Storage Door", path: "storage/cold-door", desc: "Door left open & spoilage ₹ risk", payload: { open_minutes: 9.5, room_temp_c: 7.8 } },
      { title: "Grain Silo Leak", path: "storage/silo-leak", desc: "Wet patch & tarpaulin slip alert", payload: { wet_patch_detected: true, tarp_displaced: true } },
      { title: "Borewell Pump House", path: "storage/borewell-pump", desc: "Dry-run & starter tamper watch", payload: { dry_run_detected: false, unauthorized_person: true } },
      { title: "Canal / Drip Overflow", path: "storage/canal-overflow", desc: "Header burst & field flooding", payload: { overflow_detected: true, block_name: "Plot B Drip" } },
      { title: "Pesticide Store Lock", path: "storage/chemical-lock", desc: "After-hours entry & spill alert", payload: { unauthorized_entry: true, spill_detected: false } },
      { title: "Godown Rodent Watch", path: "storage/rodent-godown", desc: "Night pest activity in paddy store", payload: { rodent_detections_night: 4, godown: "Paddy Store 1" } },
      { title: "Packhouse Grading", path: "storage/packhouse-grading", desc: "Crate sorting & label SOP check", payload: { crates_packed: 64, labels_missing: 3 } },
      { title: "Weighbridge Match", path: "storage/weighbridge", desc: "Visual load vs declared tonnes", payload: { visual_fill_pct: 65, declared_tonnes: 8.5 } },
      { title: "DG Generator Fuel", path: "storage/generator-fuel", desc: "Backup diesel siphoning guard", payload: { night_siphoning: true, cap_open: true } },
      { title: "Mandi Dispatch Seal", path: "storage/mandi-seal", desc: "Harvest truck seal photo proof", payload: { truck_plate: "KA01AG4455", seal_verified: true } },
    ],
  },
  {
    id: "ops",
    label: "Machinery, Labor & Briefs (10)",
    items: [
      { title: "Tractor Checkout", path: "ops/tractor-checkout", desc: "Implement return & shed log", payload: { equipment: "Tractor-JD5050", returned_on_time: false } },
      { title: "Sprayer PPE Check", path: "ops/sprayer-ppe", desc: "Mask, gloves & goggles compliance", payload: { workers: 4, ppe_compliant: 3 } },
      { title: "Harvester Downtime", path: "ops/harvester-downtime", desc: "Idle machine ₹ cost estimator", payload: { idle_minutes: 45, hourly_cost_rupees: 1800 } },
      { title: "Well & Pit Fall Guard", path: "ops/well-pit-guard", desc: "Open borewell & lone-worker alert", payload: { person_near_edge: true, lone_worker: true } },
      { title: "Labor Attendance", path: "ops/labor-attendance", desc: "Field shift headcount muster", payload: { expected_workers: 18, present_workers: 16 } },
      { title: "Tractor Fuel Guard", path: "ops/tractor-fuel", desc: "Night tank siphoning detection", payload: { off_hours_person_near_tank: true } },
      { title: "Morning Farm Brief", path: "summary/morning-brief", desc: "Multilingual owner brief (EN/TA/HI)", payload: null },
      { title: "24h Farm Highlights", path: "summary/highlights", desc: "Top saved crop & dairy value", payload: null },
      { title: "Protection Scorecard", path: "summary/protection-score", desc: "Daily farm protection score", payload: null },
      { title: "Plot Leaderboard", path: "summary/plot-leaderboard", desc: "Multi-plot safety ranking", payload: null },
    ],
  },
];

export default function FarmingCockpitPage() {
  const [lang, setLang] = useState("en");
  const [activeTab, setActiveTab] = useState("crop");
  const [msg, setMsg] = useState("");

  const { data: cockpit, refetch } = useQuery({
    queryKey: ["farming-cockpit", lang],
    queryFn: () => api.farmingCommandCenter(lang),
  });

  const currentTab = FARMING_TABS.find((t) => t.id === activeTab) || FARMING_TABS[0];

  async function runCheck(item) {
    try {
      const res = await api.farmingCall(item.path, item.payload);
      setMsg(`${item.title}: ${JSON.stringify(res)}`);
      refetch();
    } catch (e) {
      setMsg(`${item.title} error: ${e.message}`);
    }
  }

  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <div className="glass-panel border-beam card-3d overflow-hidden rounded-3xl border border-emerald-200/80 p-6">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-7">
            <span className="inline-block rounded-full bg-emerald-50 px-3 py-1 text-[11px] font-extrabold uppercase tracking-wider text-emerald-700">
              Business 5 · Smart Farming &amp; Agri-Ops AI (40 Modules)
            </span>
            <h2 className="text-2xl font-extrabold text-slate-900 sm:text-3xl">
              Smart Farming &amp; Dairy Command Cockpit
            </h2>
            <p className="text-sm text-slate-600">
              Wild-animal deterrence, cattle &amp; poultry care, cold-storage spoilage guard, borewell pump watch, and mandi dispatch proof.
            </p>
            <LanguageSelector value={lang} onChange={setLang} />
          </div>
          <div className="lg:col-span-5">
            <div className="overflow-hidden rounded-2xl border border-emerald-100 shadow-lg">
              <img
                src="/images/farming-3d.jpg"
                alt="3D Smart Farm AI Twin"
                className="aspect-video w-full object-cover transition duration-700 hover:scale-105"
              />
            </div>
          </div>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-emerald-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-emerald-500 to-teal-500" />
          <p className="text-xs font-bold text-slate-500">Farm Protection Score</p>
          <p className="mt-1 text-3xl font-extrabold text-emerald-600">{cockpit?.protection_score ?? 100}%</p>
          <p className="mt-1 text-xs text-slate-500">Status: {cockpit?.verdict || "PROTECTED"}</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-amber-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-amber-400 to-orange-500" />
          <p className="text-xs font-bold text-slate-500">Agri Events (24h)</p>
          <p className="mt-1 text-3xl font-extrabold text-amber-600">{cockpit?.events_24h ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Perimeter, barn &amp; cold-room</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-cyan-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-cyan-400 to-blue-500" />
          <p className="text-xs font-bold text-slate-500">Cameras Online</p>
          <p className="mt-1 text-3xl font-extrabold text-indigo-700">
            {cockpit?.cameras_online ?? 0}/{cockpit?.cameras_total ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">Solar, barn &amp; gate feeds</p>
        </div>
        <div className="glass-panel card-3d cursor-pointer rounded-2xl border border-violet-200/80 p-4">
          <div className="mb-2 h-1 w-12 rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-500" />
          <p className="text-xs font-bold text-slate-500">Active AI Modules</p>
          <p className="mt-1 text-3xl font-extrabold text-violet-700">{cockpit?.features_count ?? 40}</p>
          <p className="mt-1 text-xs text-slate-500">4 organized farm departments</p>
        </div>
      </div>

      <MarqueeTicker
        tone="indigo"
        items={[
          "WILD BOAR & STRAY CATTLE DETERRENT",
          "CALVING DISTRESS & MILKING HYGIENE",
          "COLD STORAGE SPOILAGE & SILO LEAK GUARD",
          "BOREWELL PUMP & MANDI DISPATCH PROOF",
          "TRACTOR FUEL & SPRAYER PPE COMPLIANCE",
        ]}
      />

      {/* Morning Brief Banner */}
      <div className="glass-panel rounded-2xl border border-emerald-200/80 p-4">
        <p className="text-xs font-extrabold uppercase tracking-wider text-emerald-700">Daily Farm Brief ({lang.toUpperCase()})</p>
        <p className="mt-1 text-sm font-semibold text-slate-800">{cockpit?.morning_brief || "Loading farm brief..."}</p>
      </div>

      {/* 4 Clean Sub-Tabs (10 features each = 40 features) */}
      <div className="flex flex-wrap gap-2">
        {FARMING_TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setActiveTab(t.id)}
            className={`btn-3d rounded-xl px-4 py-2 text-xs font-extrabold transition ${
              activeTab === t.id
                ? "bg-gradient-to-r from-emerald-600 to-teal-600 text-white shadow-md"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-emerald-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {msg && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-bold text-emerald-900 break-all">
          {msg}
        </div>
      )}

      {/* 10 Feature Cards for Selected Tab */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {currentTab.items.map((item) => (
          <div key={item.path} className="glass-panel card-3d flex flex-col justify-between rounded-2xl border border-slate-200 p-4">
            <div>
              <h4 className="text-sm font-extrabold text-slate-900">{item.title}</h4>
              <p className="mt-1 text-xs text-slate-500">{item.desc}</p>
            </div>
            <button
              onClick={() => runCheck(item)}
              className="btn-3d mt-4 w-full rounded-xl bg-emerald-600 px-3 py-2 text-xs font-extrabold text-white hover:bg-emerald-700"
            >
              Run AI Check
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
