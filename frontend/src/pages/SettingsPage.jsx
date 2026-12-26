import React, { useEffect, useState } from "react";
import { LabsBadge, PageHeader } from "../components/ui.jsx";
import { useLang } from "../i18n/index.jsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import RecordingSettings from "../components/RecordingSettings.jsx";
import { BrowserAlerts, COMMON_ZONES, EmailAlerts, TelegramGuide } from "../components/AlertChannelSettings.jsx";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function SettingsPage() {
  const { t } = useLang();
  const qc = useQueryClient();
  const { data: alertData } = useQuery({ queryKey: ["alertSettings"], queryFn: api.getAlertSettings });
  const { data: agentsData } = useQuery({ queryKey: ["edgeAgents"], queryFn: api.listAgents });
  const { data: modulesData } = useQuery({ queryKey: ["modules"], queryFn: api.listModules });
  const { data: vertData } = useQuery({ queryKey: ["verticals"], queryFn: api.listVerticals });
  const { data: secData } = useQuery({ queryKey: ["securityStatus"], queryFn: api.securityStatus });
  const { data: intData } = useQuery({ queryKey: ["integrationsStatus"], queryFn: api.integrationsStatus });
  const [intMsg, setIntMsg] = useState("");

  const [chatId, setChatId] = useState("");
  const [botToken, setBotToken] = useState("");
  const [quietStart, setQuietStart] = useState("");
  const [quietEnd, setQuietEnd] = useState("");
  const [minSeverity, setMinSeverity] = useState("medium");
  const [privacyBlur, setPrivacyBlur] = useState(true);
  const [timeZone, setTimeZone] = useState("Asia/Kolkata");
  const [allowHigh, setAllowHigh] = useState(true);
  const [reportHour, setReportHour] = useState("");
  const [openDays, setOpenDays] = useState([]);
  const [openStart, setOpenStart] = useState("09:00");
  const [openEnd, setOpenEnd] = useState("21:00");
  const [savedMsg, setSavedMsg] = useState("");

  const [agentName, setAgentName] = useState("Edge Box #1");
  const [newApiKey, setNewApiKey] = useState("");
  const [installerName, setInstallerName] = useState("Ravi CCTV Partner");
  const [qrData, setQrData] = useState(null);
  const [dpdpPack, setDpdpPack] = useState(null);
  const [invName, setInvName] = useState("");
  const [invEmail, setInvEmail] = useState("");
  const [invPass, setInvPass] = useState("");
  const [invRole, setInvRole] = useState("manager");
  const [invMsg, setInvMsg] = useState("");

  const { data: usersData } = useQuery({
    queryKey: ["orgUsers"],
    queryFn: api.listUsers,
    retry: false,
  });

  // Fill the form from the server once. A background refresh must not wipe what the owner is typing.
  const [formLoaded, setFormLoaded] = useState(false);
  useEffect(() => {
    if (!alertData || formLoaded) return;
    setFormLoaded(true);
    if (alertData.organization) {
      setQuietStart(alertData.organization.quiet_hours_start ?? "");
      setQuietEnd(alertData.organization.quiet_hours_end ?? "");
      setPrivacyBlur(alertData.organization.privacy_blur_default ?? true);
      setTimeZone(alertData.organization.timezone || "Asia/Kolkata");
      setAllowHigh(alertData.organization.quiet_hours_allow_high ?? true);
      setReportHour(alertData.organization.report_hour ?? "");
      const oh = alertData.organization.opening_hours;
      setOpenDays(oh?.days || []);
      if (oh?.start) setOpenStart(oh.start);
      if (oh?.end) setOpenEnd(oh.end);
    }
    const tg = (alertData?.alert_channels || []).find((c) => c.type === "telegram");
    if (tg) {
      setChatId(tg.config_json?.chat_id || "");
      setMinSeverity(tg.min_severity || "medium");
    }
  }, [alertData, formLoaded]);

  const saveAlertMut = useMutation({
    mutationFn: api.saveAlertSettings,
    onSuccess: () => {
      setBotToken("");
      setSavedMsg("Alert settings saved.");
      qc.invalidateQueries({ queryKey: ["alertSettings"] });
    },
  });

  const createAgentMut = useMutation({
    mutationFn: api.createAgent,
    onSuccess: (res) => {
      setNewApiKey(res.api_key);
      qc.invalidateQueries({ queryKey: ["edgeAgents"] });
    },
  });

  const deleteAgentMut = useMutation({
    mutationFn: api.deleteAgent,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["edgeAgents"] }),
  });

  const agents = agentsData?.edge_agents || [];
  const modules = modulesData?.modules || [];

  return (
    <div className="space-y-8">
      <PageHeader title={t("nav.settings")} subtitle={t("set.subtitle")} />
      {/* Telegram & Quiet Hours */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          saveAlertMut.mutate({
            chat_id: chatId,
            bot_token: botToken || undefined,
            min_severity: minSeverity,
            quiet_hours_start: quietStart === "" ? null : Number(quietStart),
            quiet_hours_end: quietEnd === "" ? null : Number(quietEnd),
            privacy_blur_default: privacyBlur,
            timezone: timeZone,
            quiet_hours_allow_high: allowHigh,
            report_hour: reportHour === "" ? null : Number(reportHour),
            opening_hours: openDays.length ? { days: openDays, start: openStart, end: openEnd } : {},
            enabled: true,
          });
        }}
        className="rounded-card border border-slate-200 p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xl font-bold text-slate-900">Telegram, quiet hours and reports</h2>
            <p className="text-xs text-slate-600">Alerts arrive in Telegram with the photo, the clip and the rule that sent them. Which events alert is set on the Alert rules page.</p>
          </div>
          <button type="submit" className="rounded-control bg-indigo-600 px-5 py-2 text-xs font-bold text-white">
            Save Alert Settings
          </button>
        </div>

        {savedMsg && <p className="rounded-control bg-emerald-50 px-3 py-2 text-xs font-bold text-emerald-700">{savedMsg}</p>}
        {saveAlertMut.error && <p className="rounded-control bg-rose-50 px-3 py-2 text-xs font-bold text-rose-700" role="alert">{saveAlertMut.error.message}</p>}
        <TelegramGuide onPick={(id) => setChatId(id)} />

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="field-label">Telegram chat ID
            <input type="text" value={chatId} onChange={(e) => setChatId(e.target.value)} placeholder="Telegram Chat ID" className="input mt-1" />
          </label>
          <label className="field-label">Bot token
            <input type="password" value={botToken} onChange={(e) => setBotToken(e.target.value)} placeholder="Bot Token (encrypted)" autoComplete="off" className="input mt-1" />
          </label>
          <label className="field-label">Send alerts from
            <select value={minSeverity} onChange={(e) => setMinSeverity(e.target.value)} className="input mt-1">
              <option value="low">Low and above</option>
              <option value="medium">Medium and above</option>
              <option value="high">High and above</option>
            </select>
          </label>
          <label className="field-label">Quiet from (hour, 0–23)
            <input type="number" min={0} max={23} value={quietStart} onChange={(e) => setQuietStart(e.target.value)} placeholder="Quiet from (hour)" className="input mt-1" />
          </label>
          <label className="field-label">Quiet until (hour, 0–23)
            <input type="number" min={0} max={23} value={quietEnd} onChange={(e) => setQuietEnd(e.target.value)} placeholder="Quiet until (hour)" className="input mt-1" />
          </label>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="text-xs font-semibold text-slate-700">Shop time zone
            <input list="tz-list" value={timeZone} onChange={(e) => setTimeZone(e.target.value)} className="mt-1 w-full rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs" />
            <datalist id="tz-list">{COMMON_ZONES.map((z) => <option key={z} value={z} />)}</datalist>
          </label>
          <label className="text-xs font-semibold text-slate-700">Send yesterday's report at (hour, shop time)
            <select value={reportHour} onChange={(e) => setReportHour(e.target.value)} className="mt-1 w-full rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
              <option value="">Don't send reports</option>
              {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
            </select>
          </label>
          <label className="flex items-end gap-2 pb-2 text-xs font-semibold text-slate-700">
            <input type="checkbox" checked={allowHigh} onChange={(e) => setAllowHigh(e.target.checked)} className="h-4 w-4 accent-indigo-600" />
            Still send high and critical alerts during quiet hours
          </label>
        </div>
        <p className="text-xs text-slate-600">Quiet hours and the report use the shop's time zone. The weekly report is sent on Monday at the same hour.</p>
        <fieldset className="space-y-2" data-testid="opening-hours" disabled={!formLoaded}>
          <legend className="text-sm font-semibold text-slate-900">Opening hours</legend>
          <p className="text-xs text-slate-600">Used by rules that say “during opening hours” or “when the shop is closed”. Leave every day unticked if you don't want to set them.</p>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Open on">
            {DAY_NAMES.map((d, i) => (
              <label key={d} className={`flex min-h-touch cursor-pointer items-center gap-1.5 rounded-control border px-3 text-sm ${openDays.includes(i) ? "border-brand bg-brand-soft text-ink" : "border-line text-ink-soft"}`}>
                <input type="checkbox" className="h-4 w-4" checked={openDays.includes(i)}
                  onChange={(e) => setOpenDays((ds) => (e.target.checked ? [...ds, i].sort() : ds.filter((x) => x !== i)))} />
                {d}
              </label>
            ))}
          </div>
          <div className="flex flex-wrap gap-3">
            <label className="field-label">Opens at
              <input type="time" value={openStart} onChange={(e) => setOpenStart(e.target.value)} className="input mt-1" disabled={!openDays.length} />
            </label>
            <label className="field-label">Closes at
              <input type="time" value={openEnd} onChange={(e) => setOpenEnd(e.target.value)} className="input mt-1" disabled={!openDays.length} />
            </label>
          </div>
        </fieldset>
        <label className="flex cursor-pointer items-start gap-2 text-xs font-semibold text-slate-700">
          <input
            type="checkbox"
            checked={privacyBlur}
            onChange={(e) => setPrivacyBlur(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-indigo-600"
          />
          <span>
            Blur faces in alert snapshots, alert clips and live view. The shop's CamTrack PC blurs them before the picture
            leaves it.
            <span className="mt-1 block font-normal text-slate-600">
              Best effort: it finds faces looking towards the camera, and can miss faces turned away or very small. Recordings
              kept on the shop PC, and recorded footage you ask to watch, are not blurred.
            </span>
          </span>
        </label>
      </form>

      <EmailAlerts />

      <RecordingSettings />

      {/* Phase 9: Team & RBAC Management */}
      <div className="rounded-card border border-slate-200 p-6 space-y-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Team &amp; Role Management</h2>
          <p className="text-xs text-slate-600">
            Owners can invite managers or installers with scoped permissions.
          </p>
        </div>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setInvMsg("");
            try {
              await api.inviteUser({ name: invName, email: invEmail, password: invPass, role: invRole });
              setInvName("");
              setInvEmail("");
              setInvPass("");
              setInvMsg("User invited!");
              qc.invalidateQueries({ queryKey: ["orgUsers"] });
            } catch (err) {
              setInvMsg(err.message);
            }
          }}
          className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5"
        >
          <label className="field-label">Full name
            <input type="text" name="name" autoComplete="off" value={invName} onChange={(e) => setInvName(e.target.value)} className="input mt-1" />
          </label>
          <label className="field-label">Email
            <input type="email" name="email" autoComplete="off" spellCheck={false} value={invEmail} onChange={(e) => setInvEmail(e.target.value)} className="input mt-1" />
          </label>
          <label className="field-label">Password (at least 6)
            <input type="password" name="new-password" autoComplete="new-password" value={invPass} onChange={(e) => setInvPass(e.target.value)} className="input mt-1" />
          </label>
          <label className="field-label">Role
            <select value={invRole} onChange={(e) => setInvRole(e.target.value)} className="input mt-1">
              <option value="manager">Manager</option>
              <option value="installer">Installer</option>
            </select>
          </label>
          <button type="submit" className="btn btn-primary">Invite person</button>
        </form>
        {invMsg && <p className="text-xs font-bold text-indigo-700">{invMsg}</p>}
        {usersData?.users && (
          <div className="flex flex-wrap gap-2">
            {usersData.users.map((u) => (
              <span key={u.id} className="rounded-control border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold">
                {u.name} ({u.email}) · <strong className="text-indigo-600">{u.role}</strong>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Edge Agent Keys */}
      <div className="rounded-card border border-slate-200 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-slate-900">Shop PC keys</h2>
            <p className="text-xs text-slate-600">Each shop PC that runs CamTrack uses its own key. Pair new PCs from Cameras &amp; Sites; keys here are for manual setups.</p>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={agentName}
              aria-label="Name of the new shop PC"
              onChange={(e) => setAgentName(e.target.value)}
              className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <button
              onClick={() => createAgentMut.mutate({ name: agentName })}
              className="rounded-control bg-indigo-600 px-4 py-2 text-xs font-bold text-white"
            >
              + Create Edge Agent
            </button>
          </div>
        </div>

        {newApiKey && (
          <div className="rounded-card border border-amber-200 bg-amber-50 p-4 text-xs">
            <p className="font-bold text-amber-900">Copy this API key now (shown only once):</p>
            <p className="mt-1 font-mono font-bold text-indigo-700">{newApiKey}</p>
          </div>
        )}

        <ul className="space-y-2">
          {agents.map((a) => (
            <li
              key={a.id}
              className="flex items-center justify-between rounded-control border border-slate-200 bg-white px-4 py-2.5 text-xs"
            >
              <div>
                <span className="font-bold text-slate-800">{a.name}</span>
                <span className="ml-3 text-slate-600">
                  Last heartbeat: {a.last_heartbeat_at ? new Date(a.last_heartbeat_at).toLocaleString() : "Never"}
                </span>
              </div>
              <button
                onClick={() => deleteAgentMut.mutate(a.id)}
                className="font-bold text-rose-700 hover:text-rose-700"
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      </div>

      {/* DPDP Compliance & Signage Pack */}
      <div className="rounded-card border border-slate-200 p-6 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xl font-bold text-slate-900">India DPDP Compliance &amp; Signage Pack</h2>
            <p className="text-xs text-slate-600">
              Generate printable premises notice and employee consent text for your business.
            </p>
          </div>
          <button
            type="button"
            onClick={async () => setDpdpPack(await api.dpdpPack())}
            className="rounded-control bg-emerald-700 px-4 py-2 text-xs font-bold text-white"
          >
            Generate DPDP Notice
          </button>
        </div>
        {dpdpPack && (
          <div className="grid gap-4 sm:grid-cols-2">
            <pre className="whitespace-pre-wrap rounded-card bg-slate-50 p-4 font-sans text-xs text-slate-700">
              {dpdpPack.signage_text}
            </pre>
            <div className="rounded-card bg-emerald-50/70 p-4 text-xs font-medium text-emerald-900">
              <p className="font-bold">Employee Notice</p>
              <p className="mt-1">{dpdpPack.employee_notice}</p>
            </div>
          </div>
        )}
      </div>

      {/* Server security checks (each one actually tested; no invented score) */}
      {secData && (
        <div className="rounded-card border border-emerald-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-xl font-bold text-slate-900">Server security checks</h2>
              <p className="mt-1 text-sm text-slate-600">
                {secData.checks_passed} of {secData.checks_total} checks pass
              </p>
            </div>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {secData.checks.map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between rounded-control border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
              >
                <span className="font-semibold text-slate-700">{c.label}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-bold ${
                    c.status === "PASS"
                      ? "bg-emerald-100 text-emerald-700"
                      : c.status === "DEV_MODE"
                      ? "bg-sky-100 text-sky-700"
                      : "bg-amber-100 text-amber-700"
                  }`}
                >
                  {c.status === "DEV_MODE" ? "Dev mode" : c.status === "PASS" ? "Pass" : c.status === "FAIL" ? "Fail" : c.status}
                </span>
              </div>
            ))}
          </div>
          {(secData.notes || []).length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-xs text-slate-600">
              {secData.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <section aria-labelledby="settings-labs" className="space-y-4 border-t border-line pt-6">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="settings-labs" className="section-title">{t("set.labs")}</h2>
          <LabsBadge withText />
        </div>
      {/* Business Vertical Personalization */}
      {vertData && (
        <div className="rounded-card border border-indigo-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700">
                Active Pack: {vertData.active_pack?.name}
              </span>
              <h2 className="mt-1 text-xl font-bold text-slate-900">Business Personalization Pack</h2>
              <p className="text-xs text-slate-600">
                Tailors KPIs, SOP spot checks, default zones, and signature wow feature to your exact business type.
              </p>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(vertData.packs || []).map((p) => {
              const isActive = p.key === vertData.active_business_type;
              return (
                <button
                  key={p.key}
                  type="button"
                  onClick={async () => {
                    await api.applyVertical(p.key);
                    qc.invalidateQueries({ queryKey: ["verticals"] });
                    qc.invalidateQueries({ queryKey: ["me"] });
                  }}
                  className={`rounded-card border p-4 text-left transition ${
                    isActive
                      ? "border-indigo-500 bg-indigo-50/70 shadow-sm"
                      : "border-slate-200 bg-white hover:border-indigo-300"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span className="text-slate-900">{p.name}</span>
                    {isActive && <span className="text-indigo-600">Active ✓</span>}
                  </div>
                  <p className="mt-1.5 text-xs font-semibold text-emerald-700">Wow: {p.wow_feature}</p>
                  <p className="mt-1 text-xs text-slate-600">SOPs: {p.sop_checks.join(" · ")}</p>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Phase 6: One-QR Installer Partner Portal */}
      <div className="rounded-card border border-slate-200 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-slate-900">One-QR Installer Partner Onboarding</h2>
            <p className="text-xs text-slate-600">
              Generate a scannable QR that a CCTV installer can use to set up a shop.
            </p>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={installerName}
              aria-label="Installer partner name"
              onChange={(e) => setInstallerName(e.target.value)}
              className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                const res = await api.createInstallerQr(installerName, window.location.origin);
                setQrData(res);
              }}
              className="rounded-control bg-fuchsia-600 px-4 py-2 text-xs font-bold text-white"
            >
              Generate Onboarding QR
            </button>
          </div>
        </div>
        {qrData && (
          <div className="flex flex-wrap items-center gap-5 rounded-card border border-indigo-100 bg-indigo-50/50 p-4">
            <div
              className="h-32 w-32 shrink-0 rounded-card bg-white p-2 shadow-sm [&>svg]:h-full [&>svg]:w-full"
              dangerouslySetInnerHTML={{ __html: qrData.qr_svg }}
            />
            <div className="space-y-1.5 text-xs">
              <p className="font-bold text-slate-800">Installer: {qrData.installer.installer_name}</p>
              <p className="break-all font-mono text-indigo-700">{qrData.onboarding_url}</p>
              {qrData.checklist.map((s, idx) => (
                <p key={idx} className="text-slate-600">
                  {s}
                </p>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Phase 5: Notifications & Billing Integrations */}
      {intData && (
        <div className="rounded-card border border-indigo-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700">
                Notifications &amp; Billing Integrations
              </span>
              <h2 className="mt-1 text-xl font-bold text-slate-900">
                Telegram, Web Push, WhatsApp &amp; Razorpay Status
              </h2>
            </div>
            <span className="rounded-control bg-slate-100 px-3 py-1 text-xs font-bold text-slate-700">
              Tier: {intData.razorpay?.subscription_tier || "starter"}
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-card border border-slate-200 bg-white p-3 space-y-2">
              <p className="font-bold text-slate-900">Telegram Alerts</p>
              <p className={intData.telegram?.enabled ? "text-emerald-700 font-semibold" : "text-slate-600"}>
                {intData.telegram?.enabled ? "Enabled" : "Not configured"}
              </p>
              <button
                type="button"
                onClick={async () => {
                  try {
                    await api.testTelegramAlert();
                    setIntMsg("Telegram test alert sent.");
                  } catch (err) {
                    setIntMsg(err.message);
                  }
                }}
                className="rounded-lg bg-indigo-50 px-2.5 py-1 font-bold text-indigo-700"
              >
                Send test alert
              </button>
            </div>
            <BrowserAlerts />
            <div className="rounded-card border border-slate-200 bg-white p-3 space-y-1">
              <p className="font-bold text-slate-900">WhatsApp Cloud API</p>
              <p className={intData.whatsapp?.feature_enabled ? "text-emerald-700 font-semibold" : "text-amber-700 font-semibold"}>
                {intData.whatsapp?.feature_enabled ? "Feature flag ON" : "Disabled (feature-flagged)"}
              </p>
              <p className="text-slate-600">
                Credentials: {intData.whatsapp?.credentials_configured ? "Configured" : "Not set"}
              </p>
            </div>
            <div className="rounded-card border border-slate-200 bg-white p-3 space-y-1">
              <p className="font-bold text-slate-900">Razorpay Sandbox</p>
              <p className={intData.razorpay?.webhook_secret_configured ? "text-emerald-700 font-semibold" : "text-slate-600"}>
                Webhook: {intData.razorpay?.webhook_secret_configured ? "Ready" : "Secret not set"}
              </p>
              <p className="text-slate-600">
                API Keys: {intData.razorpay?.credentials_configured ? "Configured" : "Not set"}
              </p>
            </div>
          </div>
          {intMsg && <p className="text-xs font-semibold text-indigo-700">{intMsg}</p>}
        </div>
      )}

      {/* Open-Source GitHub Hub */}
      <div className="space-y-3">
        <h2 className="text-xl font-bold text-slate-900">
          Open-Source Stack ({modules.length} Free Permissive GitHub Repos)
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map((m) => (
            <div key={m.key} className="rounded-card border border-slate-200 p-4">
              <div className="flex items-center justify-between text-xs font-bold">
                <span className="text-indigo-600">{m.phase}</span>
                <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-emerald-700">{m.license}</span>
              </div>
              <h3 className="mt-2 text-sm font-bold text-slate-900">{m.name}</h3>
              <a href={m.url} target="_blank" rel="noreferrer" className="font-mono text-xs text-indigo-600 hover:underline">
                {m.repo} ↗
              </a>
              <p className="mt-1.5 text-xs text-slate-600">{m.description}</p>
            </div>
          ))}
        </div>
      </div>
      </section>
    </div>
  );
}
