import React, { Suspense, lazy, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, clearTokens, getToken } from "./api.js";
import { LoginPage, RegisterPage } from "./pages/AuthPages.jsx";
import { CommandPalette, CommandPaletteTrigger, LiveTickerBar, MotionPage } from "./components/MotionUI.jsx";

const AddCameraWizardPage = lazy(() => import("./pages/AddCameraWizardPage.jsx"));
const ClearCamHubPage = lazy(() => import("./pages/ClearCamHubPage.jsx"));
const DashboardPage = lazy(() => import("./pages/DashboardPage.jsx"));
const EventsPage = lazy(() => import("./pages/EventsPage.jsx"));
const FarmingCockpitPage = lazy(() => import("./pages/FarmingCockpitPage.jsx"));
const IndustrialCockpitPage = lazy(() => import("./pages/IndustrialCockpitPage.jsx"));
const OperationsPage = lazy(() => import("./pages/OperationsPage.jsx"));
const OwnerReportPage = lazy(() => import("./pages/OwnerReportPage.jsx"));
const PricingPage = lazy(() => import("./pages/PricingPage.jsx"));
const RestaurantCockpitPage = lazy(() => import("./pages/RestaurantCockpitPage.jsx"));
const RetailCockpitPage = lazy(() => import("./pages/RetailCockpitPage.jsx"));
const ServicesCockpitPage = lazy(() => import("./pages/ServicesCockpitPage.jsx"));
const SettingsPage = lazy(() => import("./pages/SettingsPage.jsx"));
const SitesCamerasPage = lazy(() => import("./pages/SitesCamerasPage.jsx"));
const VisionToolsPage = lazy(() => import("./pages/VisionToolsPage.jsx"));
const PainPointsPage = lazy(() => import("./pages/PainPointsPage.jsx"));
const VerticalAIPage = lazy(() => import("./pages/VerticalAIPage.jsx"));
const WorkerEfficiencyPage = lazy(() => import("./pages/WorkerEfficiencyPage.jsx"));
const ZoneEditorPage = lazy(() => import("./pages/ZoneEditorPage.jsx"));

function RequireAuth({ children }) {
  if (!getToken()) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

const NAV = [
  { to: "/", label: "Dashboard" },
  { to: "/retail", label: "Retail Cockpit" },
  { to: "/restaurant", label: "Kitchen Cockpit" },
  { to: "/industrial", label: "Factory & Dock" },
  { to: "/services", label: "Services & Campus" },
  { to: "/farming", label: "Farming & Agri" },
  { to: "/clearcam", label: "ClearCam NVR" },
  { to: "/sites", label: "Sites & Cameras" },
  { to: "/events", label: "Events" },
  { to: "/reports", label: "Owner Report" },
  { to: "/ops", label: "Operations" },
  { to: "/tools", label: "Vision Tools" },
  { to: "/settings", label: "Settings" },
  { to: "/pricing", label: "Pricing" },
  { to: "/vertical-ai", label: "🧠 Vertical AI" },
  { to: "/pain-points", label: "🩺 Pain Points" },
  { to: "/efficiency", label: "👷 Efficiency AI" },
];

export default function App() {
  const loc = useLocation();
  const nav = useNavigate();
  const hasToken = Boolean(getToken());
  const [cmdOpen, setCmdOpen] = useState(false);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const { data: meData } = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
    enabled: hasToken,
  });

  return (
    <div className="bg-grid-pattern relative min-h-screen overflow-x-hidden bg-gradient-to-br from-indigo-50/90 via-fuchsia-50/70 to-cyan-50/90 text-slate-900">
      <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
        <div className="animate-float-slow absolute -left-24 -top-24 h-[28rem] w-[28rem] rounded-full bg-indigo-400/30 blur-3xl" />
        <div className="animate-float-slow absolute right-0 top-1/4 h-96 w-96 rounded-full bg-fuchsia-400/25 blur-3xl" />
        <div className="animate-float-slow absolute bottom-0 left-1/4 h-[26rem] w-[26rem] rounded-full bg-cyan-400/25 blur-3xl" />
        <div className="animate-float-slow absolute bottom-10 right-1/4 h-72 w-72 rounded-full bg-emerald-300/20 blur-3xl" />
      </div>

      <header className="sticky top-0 z-40 border-b border-indigo-100/80 bg-white/80 backdrop-blur-xl shadow-sm shadow-indigo-500/10">
        <div className="gradient-animate h-[3px] w-full bg-gradient-to-r from-indigo-500 via-fuchsia-500 via-cyan-500 to-emerald-500" />
        <LiveTickerBar />
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-3.5">
          <Link to="/" className="group flex items-center gap-3">
            <div className="gradient-animate flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 via-violet-600 to-fuchsia-500 text-lg font-extrabold text-white shadow-lg shadow-indigo-500/30 transition duration-300 group-hover:scale-105">
              C
            </div>
            <div>
              <h1 className="text-lg font-extrabold tracking-tight text-slate-900">CamTrack CRM</h1>
              <p className="text-[11px] font-semibold text-indigo-600">
                {meData?.organization?.name || "Multi-Tenant CCTV Analytics"}
              </p>
            </div>
          </Link>

          {hasToken ? (
            <div className="flex flex-wrap items-center gap-2">
              <nav className="flex flex-wrap items-center gap-1 rounded-2xl border border-indigo-100 bg-slate-100/85 p-1.5">
                {NAV.map((n) => (
                  <Link
                    key={n.to}
                    to={n.to}
                    className={`rounded-xl px-3.5 py-1.5 text-xs font-bold transition-all duration-300 active:scale-95 ${
                      loc.pathname === n.to
                        ? "bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 text-white shadow-md shadow-indigo-500/25"
                        : "text-slate-600 hover:bg-white/80 hover:text-indigo-700"
                    }`}
                  >
                    {n.label}
                  </Link>
                ))}
              </nav>
              <CommandPaletteTrigger onClick={() => setCmdOpen(true)} />
              <button
                onClick={() => {
                  clearTokens();
                  nav("/login");
                }}
                className="btn-3d rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-1.5 text-xs font-bold text-rose-700 hover:bg-rose-100"
              >
                Logout
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="hidden rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-bold text-emerald-700 sm:inline-flex items-center gap-1.5">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                Edge AI Online · YOLOX-Nano
              </span>
              <Link
                to="/pricing"
                className="btn-3d rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
              >
                Pricing
              </Link>
              <Link
                to="/register"
                className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-md"
              >
                Register Business
              </Link>
            </div>
          )}
        </div>
      </header>

      <CommandPalette navItems={NAV} open={cmdOpen} onClose={() => setCmdOpen(false)} />

      <main className="mx-auto max-w-7xl px-5 py-7">
        <MotionPage routeKey={loc.pathname}>
          <Suspense fallback={<div className="p-10 text-center text-sm font-bold text-indigo-600">Loading workspace...</div>}>
            <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <DashboardPage />
              </RequireAuth>
            }
          />
          <Route
            path="/retail"
            element={
              <RequireAuth>
                <RetailCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/restaurant"
            element={
              <RequireAuth>
                <RestaurantCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/industrial"
            element={
              <RequireAuth>
                <IndustrialCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/farming"
            element={
              <RequireAuth>
                <FarmingCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/clearcam"
            element={
              <RequireAuth>
                <ClearCamHubPage />
              </RequireAuth>
            }
          />
          <Route
            path="/services"
            element={
              <RequireAuth>
                <ServicesCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/farming"
            element={
              <RequireAuth>
                <FarmingCockpitPage />
              </RequireAuth>
            }
          />
          <Route
            path="/clearcam"
            element={
              <RequireAuth>
                <ClearCamHubPage />
              </RequireAuth>
            }
          />
          <Route
            path="/sites"
            element={
              <RequireAuth>
                <SitesCamerasPage />
              </RequireAuth>
            }
          />
          <Route
            path="/cameras/new"
            element={
              <RequireAuth>
                <AddCameraWizardPage />
              </RequireAuth>
            }
          />
          <Route
            path="/cameras/:id/zones"
            element={
              <RequireAuth>
                <ZoneEditorPage />
              </RequireAuth>
            }
          />
          <Route
            path="/events"
            element={
              <RequireAuth>
                <EventsPage />
              </RequireAuth>
            }
          />
          <Route
            path="/reports"
            element={
              <RequireAuth>
                <OwnerReportPage />
              </RequireAuth>
            }
          />
          <Route
            path="/ops"
            element={
              <RequireAuth>
                <OperationsPage />
              </RequireAuth>
            }
          />
          <Route
            path="/tools"
            element={
              <RequireAuth>
                <VisionToolsPage />
              </RequireAuth>
            }
          />
          <Route
            path="/settings"
            element={
              <RequireAuth>
                <SettingsPage />
              </RequireAuth>
            }
          />
          <Route
            path="/vertical-ai"
            element={
              <RequireAuth>
                <VerticalAIPage />
              </RequireAuth>
            }
          />
          <Route
            path="/pain-points"
            element={
              <RequireAuth>
                <PainPointsPage />
              </RequireAuth>
            }
          />
          <Route
            path="/efficiency"
            element={
              <RequireAuth>
                <WorkerEfficiencyPage />
              </RequireAuth>
            }
          />
            </Routes>
          </Suspense>
        </MotionPage>
      </main>
    </div>
  );
}
