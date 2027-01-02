import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import {
  BarChart3, Bell, Building2, Camera, Cctv, Lightbulb, FlaskConical, Home, Languages, LogOut, MoreHorizontal, ReceiptText, Settings,
  SlidersHorizontal, Truck, Users, X,
} from "lucide-react";
import { api, clearTokens, getToken } from "./api.js";
import { ConfirmEmailPage, ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage } from "./pages/AuthPages.jsx";
import { LANGUAGES, useLang } from "./i18n/index.jsx";
import { LabsBadge } from "./components/ui.jsx";
import { AssistantProvider, clearAssistantHistory } from "./components/AssistantPanel.jsx";

const AddCameraWizardPage = lazy(() => import("./pages/AddCameraWizardPage.jsx"));
const AlertsPage = lazy(() => import("./pages/AlertsPage.jsx"));
const BranchesPage = lazy(() => import("./pages/BranchesPage.jsx"));
const ChecksPage = lazy(() => import("./pages/ChecksPage.jsx"));
const StaffPage = lazy(() => import("./pages/StaffPage.jsx"));
const VehiclesPage = lazy(() => import("./pages/VehiclesPage.jsx"));
const RecordingToolsPage = lazy(() => import("./pages/RecordingToolsPage.jsx"));
const EventsPage = lazy(() => import("./pages/EventsPage.jsx"));
const IndustrialCockpitPage = lazy(() => import("./pages/IndustrialCockpitPage.jsx"));
const LabsPage = lazy(() => import("./pages/LabsPage.jsx"));
const LivePage = lazy(() => import("./pages/LivePage.jsx"));
const OperationalMonitorPage = lazy(() => import("./pages/OperationalMonitorPage.jsx"));
const OperationsPage = lazy(() => import("./pages/OperationsPage.jsx"));
const OwnerReportPage = lazy(() => import("./pages/OwnerReportPage.jsx"));
const PricingPage = lazy(() => import("./pages/PricingPage.jsx"));
const RestaurantCockpitPage = lazy(() => import("./pages/RestaurantCockpitPage.jsx"));
const RetailCockpitPage = lazy(() => import("./pages/RetailCockpitPage.jsx"));
const SettingsPage = lazy(() => import("./pages/SettingsPage.jsx"));
const SitesCamerasPage = lazy(() => import("./pages/SitesCamerasPage.jsx"));
const SuggestionsPage = lazy(() => import("./pages/SuggestionsPage.jsx"));
const TodayPage = lazy(() => import("./pages/TodayPage.jsx"));
const VisionToolsPage = lazy(() => import("./pages/VisionToolsPage.jsx"));
const ZoneEditorPage = lazy(() => import("./pages/ZoneEditorPage.jsx"));

// The owner's jobs (docs/plan-v2/PHASE5_DESIGN.md). `phone` = shown in the phone's bottom bar.
const NAV = [
  { to: "/", key: "nav.today", icon: Home, phone: true, end: true },
  { to: "/live", key: "nav.live", icon: Cctv, phone: true },
  { to: "/events", key: "nav.alerts", short: "nav.alertsShort", icon: Bell, phone: true },
  { to: "/reports", key: "nav.reports", icon: BarChart3, phone: true },
  { to: "/suggestions", key: "nav.suggestions", icon: Lightbulb },
  { to: "/rules", key: "nav.rules", icon: SlidersHorizontal },
  { to: "/checks", key: "nav.checks", icon: ReceiptText, managers: true },
  { to: "/staff", key: "nav.staff", icon: Users, managers: true },
  { to: "/vehicles", key: "nav.vehicles", icon: Truck, managers: true },
  { to: "/branches", key: "nav.branches", icon: Building2, managers: true },
  { to: "/sites", key: "nav.sites", icon: Camera },
  { to: "/settings", key: "nav.settings", icon: Settings },
];
// Phase 11: a login the owner limited to some branches gets only branch-scoped screens (the API closes the rest).
export const BRANCH_ROUTES = ["/branches", "/live", "/events"];
function useLimited() {
  const { data } = useQuery({ queryKey: ["me"], queryFn: api.me });
  return { limited: Array.isArray(data?.user?.site_ids), loaded: Boolean(data) };
}
// Bill, gate and staff screens are for the owner and managers only (the API refuses everyone else).
function useNav() {
  const { data } = useQuery({ queryKey: ["me"], queryFn: api.me });
  const manager = ["owner", "manager"].includes(data?.user?.role);
  if (Array.isArray(data?.user?.site_ids)) return NAV.filter((n) => BRANCH_ROUTES.includes(n.to));
  return NAV.filter((n) => !n.managers || manager);
}
// Screens whose results are not yet proven on real cameras. Reached from the Labs page.
export const LABS_ROUTES = ["/monitor", "/retail", "/restaurant", "/industrial", "/recording-tools", "/ops", "/tools"];

function RequireAuth({ children }) {
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    const out = () => setSignedOut(true);
    window.addEventListener("camtrack:signed-out", out);
    return () => window.removeEventListener("camtrack:signed-out", out);
  }, []);
  const signedIn = Boolean(getToken()) && !signedOut;
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, enabled: signedIn });
  if (!signedIn) return <Navigate to="/login" replace state={signedOut ? { ended: true } : undefined} />;
  if (me.data?.confirm_email) return <PublicLayout signedIn><ConfirmEmailPage email={me.data.user.email} sent={me.data.email_sent} /></PublicLayout>;
  return children;
}

function useLogout() {
  const queryClient = useQueryClient();
  const nav = useNavigate();
  return () => {
    clearTokens();
    clearAssistantHistory();
    queryClient.clear();
    nav("/login");
  };
}

function LanguagePicker({ id }) {
  const { lang, setLang, t } = useLang();
  return (
    <label className="flex items-center gap-2 text-sm text-ink-soft" htmlFor={id}>
      <Languages aria-hidden="true" size={18} />
      <span className="sr-only">{t("nav.language")}</span>
      <select id={id} value={lang} onChange={(e) => setLang(e.target.value)}
        className="min-h-touch rounded-control border border-line bg-surface px-2 text-sm text-ink">
        {LANGUAGES.map((l) => <option key={l.id} value={l.id} lang={l.id}>{l.label}</option>)}
      </select>
    </label>
  );
}

function SideNav({ orgName, onLogout }) {
  const { t } = useLang();
  const nav = useNav();
  const { limited } = useLimited();
  const link = ({ isActive }) =>
    `flex min-h-touch items-center gap-3 rounded-control px-3 text-sm font-medium ${
      isActive ? "bg-brand-soft text-brand" : "text-ink-soft hover:bg-canvas hover:text-ink"}`;
  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-line bg-surface lg:flex">
      <div className="border-b border-line px-5 py-4">
        <Link to="/" className="text-lg font-bold text-ink" translate="no">CamTrack</Link>
        <p className="truncate text-sm text-ink-muted">{orgName}</p>
      </div>
      <nav aria-label={t("nav.main")} className="flex-1 space-y-1 overflow-y-auto p-3">
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={link}>
            <n.icon aria-hidden="true" size={20} /> {t(n.key)}
          </NavLink>
        ))}
        {!limited && <>
          <div className="my-3 border-t border-line" />
          <NavLink to="/labs" className={link}>
            <FlaskConical aria-hidden="true" size={20} /> {t("nav.labs")}
          </NavLink>
        </>}
      </nav>
      <div className="space-y-2 border-t border-line p-3">
        <LanguagePicker id="lang-side" />
        <button type="button" onClick={onLogout} className="btn btn-ghost w-full justify-start text-ink-soft">
          <LogOut aria-hidden="true" size={18} /> {t("nav.logout")}
        </button>
      </div>
    </aside>
  );
}

function MoreSheet({ open, onClose, onLogout }) {
  const { t } = useLang();
  const nav = useNav();
  const { limited } = useLimited();
  const closeRef = useRef(null);
  const panelRef = useRef(null);
  const restoreFocus = useRef(true);
  useEffect(() => {
    if (!open) return undefined;
    restoreFocus.current = true;
    const opener = document.activeElement;
    closeRef.current?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") { onClose(); return; }
      if (e.key !== "Tab" || !panelRef.current) return;
      // Keep Tab inside the sheet while it is open (WCAG 2.1.2 / 2.4.3).
      const items = [...panelRef.current.querySelectorAll("a[href], button:not([disabled]), select, input")];
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      // Back to the "More" button, unless a link in the sheet took the owner to a new page (the page gets focus).
      if (restoreFocus.current && opener && document.contains(opener)) opener.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  const items = limited ? [] : [...nav.filter((n) => !n.phone), { to: "/labs", key: "nav.labs", icon: FlaskConical }];
  return (
    <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label={t("nav.more")}>
      <button type="button" aria-label={t("nav.close")} onClick={onClose} className="scrim-enter absolute inset-0 h-full w-full cursor-default bg-ink/40" />
      <div ref={panelRef} className="sheet-enter absolute inset-x-0 bottom-0 max-h-[85vh] overflow-y-auto overscroll-contain rounded-t-2xl bg-surface p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-float">
        <div className="mb-2 flex items-center justify-between">
          <p className="font-semibold">{t("nav.more")}</p>
          <button ref={closeRef} type="button" onClick={onClose} className="btn btn-ghost min-w-touch px-2" aria-label={t("nav.close")}>
            <X aria-hidden="true" size={20} />
          </button>
        </div>
        <nav aria-label={t("nav.more")} className="grid gap-1">
          {items.map((n) => (
            <NavLink key={n.to} to={n.to} onClick={() => { restoreFocus.current = false; onClose(); }}
              className={({ isActive }) => `flex min-h-touch items-center gap-3 rounded-control px-3 font-medium ${isActive ? "bg-brand-soft text-brand" : "text-ink"}`}>
              <n.icon aria-hidden="true" size={20} /> {t(n.key)}
            </NavLink>
          ))}
        </nav>
        <div className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3">
          <LanguagePicker id="lang-sheet" />
          <button type="button" onClick={onLogout} className="btn btn-ghost text-ink-soft">
            <LogOut aria-hidden="true" size={18} /> {t("nav.logout")}
          </button>
        </div>
      </div>
    </div>
  );
}

function BottomNav({ onMore, moreActive }) {
  const { t } = useLang();
  const nav = useNav();
  const { limited } = useLimited();
  const cls = (active) => `flex min-h-[56px] flex-1 flex-col items-center justify-center gap-0.5 text-[12px] font-medium ${active ? "text-brand" : "text-ink-muted"}`;
  return (
    <nav aria-label={t("nav.main")} className="fixed inset-x-0 bottom-0 z-40 flex border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden">
      {(limited ? nav : nav.filter((n) => n.phone)).map((n) => (
        <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => cls(isActive)}>
          <n.icon aria-hidden="true" size={22} />
          <span className="max-w-full truncate px-1">{t(n.short || n.key)}</span>
        </NavLink>
      ))}
      <button type="button" onClick={onMore} className={cls(moreActive)} aria-haspopup="dialog">
        <MoreHorizontal aria-hidden="true" size={22} />
        <span>{t("nav.more")}</span>
      </button>
    </nav>
  );
}

// Phase 11: say plainly when the phone has no connection, instead of pages that silently stop updating.
function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  return online;
}

function OfflineBanner() {
  const online = useOnline();
  if (online) return null;
  return (
    <div role="status" data-testid="offline-banner"
      className="sticky top-0 z-40 bg-warn px-4 py-2 text-center text-sm font-medium text-white lg:pl-64">
      No internet connection on this phone. Nothing new will show until it is back. The server still sends alerts to Telegram and email.
    </div>
  );
}

function PhoneTopBar({ orgName }) {
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-surface px-4 lg:hidden">
      <Link to="/" className="font-bold text-ink" translate="no">CamTrack</Link>
      <span className="ml-3 truncate text-sm text-ink-muted">{orgName}</span>
    </header>
  );
}

function LabsNotice() {
  const { t } = useLang();
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-card border border-labs/20 bg-labs-soft px-4 py-3 text-sm text-labs">
      <LabsBadge /> <span>{t("labs.explain")}.</span>
      <Link to="/labs" className="font-semibold underline">{t("nav.labs")}</Link>
    </div>
  );
}

function Shell({ children }) {
  const loc = useLocation();
  const logout = useLogout();
  const [moreOpen, setMoreOpen] = useState(false);
  const { t } = useLang();
  const { data: meData } = useQuery({ queryKey: ["me"], queryFn: api.me });
  const orgName = meData?.organization?.name || "";
  const isLabs = LABS_ROUTES.includes(loc.pathname);
  const { limited, loaded } = useLimited();
  const moreActive = ["/suggestions", "/rules", "/alerts", "/checks", "/staff", "/vehicles", "/branches", "/sites", "/settings", "/labs", ...LABS_ROUTES].some((p) => loc.pathname.startsWith(p))
    || loc.pathname.startsWith("/cameras");
  useEffect(() => setMoreOpen(false), [loc.pathname]);
  const firstRender = useRef(true);
  useEffect(() => {
    const item = [...NAV, { to: "/labs", key: "nav.labs" }].find((n) => (n.end ? loc.pathname === n.to : loc.pathname.startsWith(n.to)));
    document.title = item ? `${t(item.key)} · CamTrack` : "CamTrack";
    if (firstRender.current) { firstRender.current = false; return; }
    // Tell keyboard and screen-reader users the page changed: focus the main region, as a fresh page load would.
    document.getElementById("main")?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [loc.pathname, t]);
  return (
    <AssistantProvider>
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[60] focus:rounded-control focus:bg-surface focus:px-3 focus:py-2 focus:shadow-float">
        {t("nav.skip")}
      </a>
      <SideNav orgName={orgName} onLogout={logout} />
      <OfflineBanner />
      <PhoneTopBar orgName={orgName} />
      <main id="main" className="outline-none lg:pl-64" tabIndex={-1}>
        <div className="page">
          {isLabs && <LabsNotice />}
          <Suspense fallback={<p className="py-10 text-center text-ink-muted" role="status">{t("common.loading")}</p>}>
            {loaded && limited && !BRANCH_ROUTES.some((p) => loc.pathname.startsWith(p))
              ? <Navigate to="/branches" replace /> : children}
          </Suspense>
        </div>
      </main>
      <BottomNav onMore={() => setMoreOpen(true)} moreActive={moreActive} />
      <MoreSheet open={moreOpen} onClose={() => setMoreOpen(false)} onLogout={logout} />
    </div>
    </AssistantProvider>
  );
}

function PublicLayout({ children, signedIn = false }) {
  const { t } = useLang();
  const logout = useLogout();
  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <Link to="/" className="text-lg font-bold" translate="no">CamTrack</Link>
          <div className="flex flex-wrap items-center gap-2">
            <LanguagePicker id="lang-public" />
            {signedIn ? <button type="button" className="btn btn-secondary" onClick={logout}>{t("nav.logout")}</button> : <>
              <Link to="/pricing" className="btn btn-ghost">Pricing</Link>
              <Link to="/login" className="btn btn-secondary">Log in</Link>
            </>}
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-6xl px-4 py-8">
        <Suspense fallback={<p className="py-10 text-center text-ink-muted">{t("common.loading")}</p>}>{children}</Suspense>
      </main>
    </div>
  );
}

const authed = (el) => <RequireAuth><Shell>{el}</Shell></RequireAuth>;

export default function App() {
  const { data: regData } = useQuery({ queryKey: ["feature-registry"], queryFn: api.featureRegistry, staleTime: 60000 });
  const disabled = new Set(regData?.disabled_routes || []);
  const gate = (path, el) => (disabled.has(path) ? <Navigate to="/labs" replace /> : el);
  return (
    <Routes>
      <Route path="/login" element={<PublicLayout><LoginPage /></PublicLayout>} />
      <Route path="/register" element={<PublicLayout><RegisterPage /></PublicLayout>} />
      <Route path="/forgot-password" element={<PublicLayout><ForgotPasswordPage /></PublicLayout>} />
      <Route path="/reset-password" element={<PublicLayout><ResetPasswordPage /></PublicLayout>} />
      <Route path="/pricing" element={<PublicLayout><PricingPage /></PublicLayout>} />
      <Route path="/" element={authed(<TodayPage />)} />
      <Route path="/live" element={authed(<LivePage />)} />
      <Route path="/events" element={authed(<EventsPage />)} />
      <Route path="/reports" element={authed(<OwnerReportPage />)} />
      <Route path="/suggestions" element={gate("/suggestions", authed(<SuggestionsPage />))} />
      <Route path="/rules" element={authed(<AlertsPage />)} />
      <Route path="/alerts" element={<Navigate to="/rules" replace />} />
      <Route path="/checks" element={authed(<ChecksPage />)} />
      <Route path="/staff" element={authed(<StaffPage />)} />
      <Route path="/vehicles" element={authed(<VehiclesPage />)} />
      <Route path="/branches" element={authed(<BranchesPage />)} />
      <Route path="/sites" element={authed(<SitesCamerasPage />)} />
      <Route path="/cameras/new" element={authed(<AddCameraWizardPage />)} />
      <Route path="/cameras/:id/zones" element={authed(<ZoneEditorPage />)} />
      <Route path="/settings" element={authed(<SettingsPage />)} />
      <Route path="/labs" element={authed(<LabsPage />)} />
      <Route path="/monitor" element={gate("/monitor", authed(<OperationalMonitorPage />))} />
      <Route path="/retail" element={gate("/retail", authed(<RetailCockpitPage />))} />
      <Route path="/restaurant" element={gate("/restaurant", authed(<RestaurantCockpitPage />))} />
      <Route path="/industrial" element={gate("/industrial", authed(<IndustrialCockpitPage />))} />
      <Route path="/recording-tools" element={gate("/recording-tools", authed(<RecordingToolsPage />))} />
      <Route path="/clearcam" element={<Navigate to="/recording-tools" replace />} />
      <Route path="/ops" element={gate("/ops", authed(<OperationsPage />))} />
      <Route path="/tools" element={gate("/tools", authed(<VisionToolsPage />))} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
