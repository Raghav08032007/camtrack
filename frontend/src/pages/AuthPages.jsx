import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, setTokens } from "../api.js";
import MarqueeTicker from "../components/MarqueeTicker.jsx";

const LANDING_VERTICALS = [
  {
    badge: "Business 1 · Retail & Showrooms",
    title: "Stop Cash & Shelf Leakage",
    desc: "Detect POS voids, sweethearting, concealment, queue walk-aways, and empty shelves in real time with Tally XML sync.",
    image: "/images/retail-3d.jpg",
    accent: "from-indigo-600 to-violet-600",
    border: "border-indigo-200/80 hover:border-indigo-400",
  },
  {
    badge: "Business 2 · Restaurants & Kitchens",
    title: "Dispute-Proof Delivery & Hygiene",
    desc: "Swiggy/Zomato packing video proof, FSSAI hairnet & glove checks, Petpooja void guard, and rider handover SLA alerts.",
    image: "/images/restaurant-3d.jpg",
    accent: "from-amber-500 to-rose-500",
    border: "border-amber-200/80 hover:border-amber-400",
  },
  {
    badge: "Business 3 · Factories & Warehouses",
    title: "Zero-Accident Shop Floor & Dock",
    desc: "ISO 45001 hardhat/vest detection, forklift near-miss radar, machine OEE idle cost tracking, and loading dock detention alerts.",
    image: "/images/industrial-3d.jpg",
    accent: "from-cyan-500 to-blue-600",
    border: "border-cyan-200/80 hover:border-cyan-400",
  },
  {
    badge: "Business 4 · 6 Service Sectors",
    title: "Clinics, Schools, Societies & Fuel",
    desc: "Privacy-blurred clinic triage, school curfew & bus safety, society ALPR tailgating, petrol pump drive-off & hotel valet SLAs.",
    image: "/images/services-3d.jpg",
    accent: "from-violet-600 to-fuchsia-600",
    border: "border-fuchsia-200/80 hover:border-fuchsia-400",
  },
  {
    badge: "Business 5 · Smart Farming & Agri",
    title: "Protect Crops, Livestock & Cold-Rooms",
    desc: "40 Agri AI checks: wild-animal deterrence, cattle calving & headcount, borewell pump watch, cold-storage door & mandi dispatch proof.",
    image: "/images/farming-3d.jpg",
    accent: "from-emerald-500 to-teal-600",
    border: "border-emerald-200/80 hover:border-emerald-400",
  },
];

export function LoginPage({ onAuth }) {
  const nav = useNavigate();
  const [email, setEmail] = useState("demo@camtrack.local");
  const [password, setPassword] = useState("demo1234");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const res = await api.login({ email, password });
      setTokens(res.access_token, res.refresh_token);
      if (onAuth) onAuth(res.user);
      nav("/");
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-7">
      {/* Full-Width Hero + Sign-In Grid */}
      <div className="grid items-stretch gap-6 lg:grid-cols-12">
        {/* Left Showcase Column */}
        <div className="glass-panel card-3d flex flex-col justify-between overflow-hidden rounded-3xl border border-indigo-200/80 p-6 lg:col-span-7">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="gradient-animate inline-flex items-center gap-1.5 rounded-full bg-gradient-to-r from-indigo-600 via-violet-600 to-cyan-500 px-3.5 py-1 text-[11px] font-extrabold uppercase tracking-wider text-white shadow">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-300" />
                Edge-First Vision AI
              </span>
              <span className="rounded-full bg-indigo-50 px-3 py-1 text-[11px] font-bold text-indigo-700">
                YOLOX-Nano ONNX · EN / TA / HI
              </span>
            </div>
            <h2 className="text-3xl font-extrabold leading-tight text-slate-900 sm:text-4xl">
              Turn Existing CCTV Into{" "}
              <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-cyan-500 bg-clip-text text-transparent">
                24×7 Business Intelligence
              </span>
            </h2>
            <p className="text-sm leading-relaxed text-slate-600 sm:text-base">
              Connect any RTSP camera or Android IP Webcam in minutes. Monitor shrinkage, kitchen SOPs, factory safety, and multi-site operations from one unified command center.
            </p>
          </div>

          <div className="relative my-4 overflow-hidden rounded-2xl border border-indigo-100 shadow-lg">
            <img
              src="/images/hero-vision.jpg"
              alt="CamTrack 3D Edge AI Vision"
              className="aspect-[16/8.5] w-full object-cover transition duration-700 hover:scale-105"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-slate-950/75 via-slate-950/15 to-transparent" />
            <div className="absolute bottom-3.5 left-4 right-4 flex flex-wrap items-center justify-between gap-2 text-white">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-cyan-300">Live Multi-Zone Telemetry</p>
                <p className="text-sm font-bold">Zero cloud video upload — clips stay local &amp; encrypted</p>
              </div>
              <span className="rounded-xl bg-white/15 px-3 py-1.5 text-xs font-extrabold backdrop-blur">
                120+ AI Modules
              </span>
            </div>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-3">
            <div className="rounded-2xl border border-indigo-100 bg-indigo-50/70 px-3.5 py-2.5">
              <p className="text-xs font-extrabold text-indigo-700">Works With Any Camera</p>
              <p className="text-[11px] text-slate-600">Hikvision, CP Plus, Tapo &amp; Android IP Webcam</p>
            </div>
            <div className="rounded-2xl border border-emerald-100 bg-emerald-50/70 px-3.5 py-2.5">
              <p className="text-xs font-extrabold text-emerald-700">Instant Alerts &amp; Clips</p>
              <p className="text-[11px] text-slate-600">WhatsApp summaries, Panic Mode &amp; 15s evidence</p>
            </div>
            <div className="rounded-2xl border border-violet-100 bg-violet-50/70 px-3.5 py-2.5">
              <p className="text-xs font-extrabold text-violet-700">Multi-Tenant Security</p>
              <p className="text-[11px] text-slate-600">JWT auth, Fernet RTSP vault &amp; MFA ready</p>
            </div>
          </div>
        </div>

        {/* Right Sign-In Column */}
        <div className="flex flex-col justify-between gap-4 lg:col-span-5">
          <form onSubmit={handleSubmit} className="glass-panel card-3d flex-1 rounded-3xl border border-indigo-200/80 p-7 space-y-5">
            <div className="h-1.5 w-20 rounded-full bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-500" />
            <div>
              <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-bold text-indigo-700">
                CamTrack CCTV CRM
              </span>
              <h2 className="mt-3 text-3xl font-extrabold text-slate-900">Sign In</h2>
              <p className="mt-1 text-sm text-slate-500">
                Access your organization&rsquo;s live cameras, AI zones, and cockpit alerts.
              </p>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-slate-600">Email Address</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-medium shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              />
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-slate-600">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-medium shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              />
            </div>

            <div className="rounded-2xl border border-cyan-200/80 bg-gradient-to-r from-cyan-50 to-indigo-50 px-4 py-3 text-xs text-slate-700">
              <span className="font-extrabold text-indigo-700">Demo Account Pre-filled:</span>{" "}
              <code className="font-bold">demo@camtrack.local</code> / <code className="font-bold">demo1234</code>
            </div>

            {err && <p className="rounded-xl bg-rose-50 px-3.5 py-2.5 text-xs font-bold text-rose-600">{err}</p>}

            <button
              type="submit"
              disabled={loading}
              className="btn-3d shimmer-btn gradient-animate w-full rounded-xl bg-gradient-to-r from-indigo-600 via-fuchsia-600 to-cyan-500 py-3.5 text-sm font-extrabold text-white shadow-lg shadow-fuchsia-500/30"
            >
              {loading ? "Signing in..." : "Sign In to Command Center →"}
            </button>

            <p className="text-center text-xs font-medium text-slate-500">
              New business?{" "}
              <Link to="/register" className="font-extrabold text-indigo-600 hover:underline">
                Register Organization
              </Link>
              {" · "}
              <Link to="/pricing" className="font-extrabold text-violet-600 hover:underline">
                View Plans
              </Link>
            </p>
          </form>

          <MarqueeTicker
            tone="indigo"
            items={[
              "LIVE EDGE AI READY",
              "ZERO CLOUD VIDEO FEES",
              "15s EVIDENCE CLIPS",
              "TAMIL • HINDI • ENGLISH BRIEFS",
            ]}
          />
        </div>
      </div>

      {/* Moving Ribbon Across Full Width */}
      <MarqueeTicker
        tone="violet"
        items={[
          "RETAIL POS & SHRINKAGE GUARD",
          "CLOUD KITCHEN SWIGGY/ZOMATO PACKING PROOF",
          "FACTORY PPE & FORKLIFT SAFETY",
          "CLINIC PRIVACY BLUR & TRIAGE",
          "SCHOOL CURFEW & SOCIETY ALPR",
          "PETROL PUMP DRIVE-OFF & HOTEL VALET",
        ]}
      />

      {/* Full-Width 4 Business Verticals Coverage Section */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <span className="text-xs font-extrabold uppercase tracking-wider text-indigo-600">
              Complete Multi-Industry Platform
            </span>
            <h3 className="text-2xl font-extrabold text-slate-900">
              4 Dedicated AI Cockpits Built for Real-World Operations
            </h3>
          </div>
          <p className="text-xs font-semibold text-slate-500">
            Click Sign In above to launch any cockpit live
          </p>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
          {LANDING_VERTICALS.map((v) => (
            <div
              key={v.title}
              className={`glass-panel card-3d cursor-pointer overflow-hidden rounded-2xl border p-4 ${v.border}`}
            >
              <div className="relative overflow-hidden rounded-xl">
                <img
                  src={v.image}
                  alt={v.title}
                  className="aspect-video w-full object-cover transition duration-500 hover:scale-105"
                />
                <span
                  className={`absolute left-2.5 top-2.5 rounded-full bg-gradient-to-r ${v.accent} px-2.5 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-white shadow`}
                >
                  {v.badge}
                </span>
              </div>
              <h4 className="mt-3 text-base font-extrabold text-slate-900">{v.title}</h4>
              <p className="mt-1 text-xs leading-relaxed text-slate-600">{v.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function RegisterPage({ onAuth }) {
  const nav = useNavigate();
  const [orgName, setOrgName] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [businessType, setBusinessType] = useState("retail");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const res = await api.register({
        organization_name: orgName,
        name,
        email,
        password,
        business_type: businessType,
      });
      setTokens(res.access_token, res.refresh_token);
      if (onAuth) onAuth(res.user);
      nav("/");
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto mt-8 max-w-md animate-slide-up">
      <form onSubmit={handleSubmit} className="glass-panel card-3d rounded-3xl border border-slate-200 p-7 space-y-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Register Organization</h2>
          <p className="text-xs text-slate-500">Create your multi-tenant CCTV CRM workspace.</p>
        </div>

        <input
          type="text"
          placeholder="Business / Organization Name"
          value={orgName}
          onChange={(e) => setOrgName(e.target.value)}
          required
          className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
        />
        <select
          value={businessType}
          onChange={(e) => setBusinessType(e.target.value)}
          className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
        >
          <option value="retail">Retail / Pharmacy / Jewellery</option>
          <option value="restaurant">Restaurant / Cafe / Kitchen</option>
          <option value="factory">Factory / Workshop</option>
          <option value="warehouse">Warehouse / Godown</option>
          <option value="clinic">Clinic / Hospital</option>
        </select>
        <input
          type="text"
          placeholder="Your Full Name (Owner)"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
        />
        <input
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
        />
        <input
          type="password"
          placeholder="Password (min 6 chars)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm"
        />

        {err && <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-bold text-rose-600">{err}</p>}

        <button
          type="submit"
          disabled={loading}
          className="btn-3d w-full rounded-xl bg-gradient-to-r from-indigo-600 to-fuchsia-600 py-2.5 text-sm font-bold text-white shadow-lg"
        >
          {loading ? "Creating..." : "Create Organization"}
        </button>

        <p className="text-center text-xs text-slate-500">
          Already registered?{" "}
          <Link to="/login" className="font-bold text-indigo-600 hover:underline">
            Sign In
          </Link>
        </p>
      </form>
    </div>
  );
}
