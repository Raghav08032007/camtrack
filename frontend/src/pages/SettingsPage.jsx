import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";

export default function SettingsPage() {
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

  useEffect(() => {
    if (alertData?.organization) {
      setQuietStart(alertData.organization.quiet_hours_start ?? "");
      setQuietEnd(alertData.organization.quiet_hours_end ?? "");
      setPrivacyBlur(alertData.organization.privacy_blur_default ?? true);
    }
    const tg = (alertData?.alert_channels || []).find((c) => c.type === "telegram");
    if (tg) {
      setChatId(tg.config_json?.chat_id || "");
      setMinSeverity(tg.min_severity || "medium");
    }
  }, [alertData]);

  const saveAlertMut = useMutation({
    mutationFn: api.saveAlertSettings,
    onSuccess: () => {
      setBotToken("");
      setSavedMsg("Telegram & quiet hours saved!");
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
    <div className="space-y-8 animate-slide-up">
      {/* Phase 7: Live Security Posture Status */}
      {secData && (
        <div className="glass-panel card-3d rounded-3xl border border-emerald-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
                Phase 7 · Live Security Posture
              </span>
              <h2 className="mt-1 text-xl font-extrabold text-slate-900">
                Security &amp; Compliance Status ({secData.security_score}/100)
              </h2>
            </div>
            <span className="rounded-2xl bg-emerald-600 px-4 py-1.5 text-sm font-extrabold text-white">
              Score: {secData.security_score}%
            </span>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {secData.checks.map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
              >
                <span className="font-semibold text-slate-700">{c.label}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-extrabold ${
                    c.status === "PASS"
                      ? "bg-emerald-100 text-emerald-700"
                      : c.status === "DEV_MODE"
                      ? "bg-sky-100 text-sky-700"
                      : "bg-amber-100 text-amber-700"
                  }`}
                >
                  {c.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Business Vertical Personalization */}
      {vertData && (
        <div className="glass-panel card-3d rounded-3xl border border-indigo-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                Active Pack: {vertData.active_pack?.name}
              </span>
              <h2 className="mt-1 text-xl font-extrabold text-slate-900">Business Personalization Pack</h2>
              <p className="text-xs text-slate-500">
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
                  className={`rounded-2xl border p-4 text-left transition ${
                    isActive
                      ? "border-indigo-500 bg-indigo-50/70 shadow-sm"
                      : "border-slate-200 bg-white hover:border-indigo-300"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-extrabold">
                    <span className="text-slate-900">{p.name}</span>
                    {isActive && <span className="text-indigo-600">Active ✓</span>}
                  </div>
                  <p className="mt-1.5 text-[11px] font-semibold text-emerald-700">Wow: {p.wow_feature}</p>
                  <p className="mt-1 text-[11px] text-slate-500">SOPs: {p.sop_checks.join(" · ")}</p>
                </button>
              );
            })}
          </div>
        </div>
      )}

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
            enabled: true,
          });
        }}
        className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">Telegram Alerts &amp; Quiet Hours</h2>
            <p className="text-xs text-slate-500">Receive instant snapshots via Telegram Bot API.</p>
          </div>
          <button type="submit" className="btn-3d rounded-xl bg-indigo-600 px-5 py-2 text-xs font-bold text-white">
            Save Alert Settings
          </button>
        </div>

        {savedMsg && <p className="rounded-xl bg-emerald-50 px-3 py-2 text-xs font-bold text-emerald-700">{savedMsg}</p>}

        <div className="grid gap-3 sm:grid-cols-5">
          <input
            type="text"
            value={chatId}
            onChange={(e) => setChatId(e.target.value)}
            placeholder="Telegram Chat ID"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="password"
            value={botToken}
            onChange={(e) => setBotToken(e.target.value)}
            placeholder="Bot Token (encrypted)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <select
            value={minSeverity}
            onChange={(e) => setMinSeverity(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          >
            <option value="low">Min: Low</option>
            <option value="medium">Min: Medium</option>
            <option value="high">Min: High</option>
          </select>
          <input
            type="number"
            min={0}
            max={23}
            value={quietStart}
            onChange={(e) => setQuietStart(e.target.value)}
            placeholder="Quiet Start (UTC hr)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="number"
            min={0}
            max={23}
            value={quietEnd}
            onChange={(e) => setQuietEnd(e.target.value)}
            placeholder="Quiet End (UTC hr)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
        </div>
        <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
          <input
            type="checkbox"
            checked={privacyBlur}
            onChange={(e) => setPrivacyBlur(e.target.checked)}
            className="h-4 w-4 accent-indigo-600"
          />
          Privacy by default: auto-blur faces locally on snapshots &amp; vertical scans
        </label>
      </form>

      {/* Edge Agent Keys */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">Edge Agent API Keys</h2>
            <p className="text-xs text-slate-500">Generate an API key for your local edge-agent/config.yaml.</p>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={agentName}
              onChange={(e) => setAgentName(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <button
              onClick={() => createAgentMut.mutate({ name: agentName })}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-fuchsia-600 px-4 py-2 text-xs font-bold text-white"
            >
              + Create Edge Agent
            </button>
          </div>
        </div>

        {newApiKey && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs">
            <p className="font-bold text-amber-900">Copy this API key now (shown only once):</p>
            <p className="mt-1 font-mono font-bold text-indigo-700">{newApiKey}</p>
          </div>
        )}

        <ul className="space-y-2">
          {agents.map((a) => (
            <li
              key={a.id}
              className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs"
            >
              <div>
                <span className="font-bold text-slate-800">{a.name}</span>
                <span className="ml-3 text-slate-400">
                  Last heartbeat: {a.last_heartbeat_at ? new Date(a.last_heartbeat_at).toLocaleString() : "Never"}
                </span>
              </div>
              <button
                onClick={() => deleteAgentMut.mutate(a.id)}
                className="font-bold text-rose-500 hover:text-rose-700"
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      </div>

      {/* Phase 6: One-QR Installer Partner Portal */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">One-QR Installer Partner Onboarding</h2>
            <p className="text-xs text-slate-500">
              Generate a scannable QR for CCTV installers (20% recurring partner commission).
            </p>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={installerName}
              onChange={(e) => setInstallerName(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                const res = await api.createInstallerQr(installerName, window.location.origin);
                setQrData(res);
              }}
              className="btn-3d rounded-xl bg-gradient-to-r from-fuchsia-600 to-indigo-600 px-4 py-2 text-xs font-bold text-white"
            >
              Generate Onboarding QR
            </button>
          </div>
        </div>
        {qrData && (
          <div className="flex flex-wrap items-center gap-5 rounded-2xl border border-indigo-100 bg-indigo-50/50 p-4">
            <div
              className="h-32 w-32 shrink-0 rounded-2xl bg-white p-2 shadow-sm [&>svg]:h-full [&>svg]:w-full"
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

      {/* DPDP Compliance & Signage Pack */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">India DPDP Compliance &amp; Signage Pack</h2>
            <p className="text-xs text-slate-500">
              Generate printable premises notice and employee consent text for your business.
            </p>
          </div>
          <button
            type="button"
            onClick={async () => setDpdpPack(await api.dpdpPack())}
            className="btn-3d rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white"
          >
            Generate DPDP Notice
          </button>
        </div>
        {dpdpPack && (
          <div className="grid gap-4 sm:grid-cols-2">
            <pre className="whitespace-pre-wrap rounded-2xl bg-slate-50 p-4 font-sans text-xs text-slate-700">
              {dpdpPack.signage_text}
            </pre>
            <div className="rounded-2xl bg-emerald-50/70 p-4 text-xs font-medium text-emerald-900">
              <p className="font-bold">Employee Notice</p>
              <p className="mt-1">{dpdpPack.employee_notice}</p>
            </div>
          </div>
        )}
      </div>

      {/* Phase 9: Team & RBAC Management */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <div>
          <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
            Phase 9 · MNC Role-Based Access Control
          </span>
          <h2 className="mt-1 text-xl font-extrabold text-slate-900">Team &amp; Role Management</h2>
          <p className="text-xs text-slate-500">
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
          className="grid gap-2 sm:grid-cols-5"
        >
          <input
            type="text"
            value={invName}
            onChange={(e) => setInvName(e.target.value)}
            placeholder="Full Name"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="email"
            value={invEmail}
            onChange={(e) => setInvEmail(e.target.value)}
            placeholder="Email"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <input
            type="password"
            value={invPass}
            onChange={(e) => setInvPass(e.target.value)}
            placeholder="Password (>=6)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <select
            value={invRole}
            onChange={(e) => setInvRole(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          >
            <option value="manager">Role: Manager</option>
            <option value="installer">Role: Installer</option>
          </select>
          <button type="submit" className="btn-3d rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white">
            + Invite User
          </button>
        </form>
        {invMsg && <p className="text-xs font-bold text-indigo-700">{invMsg}</p>}
        {usersData?.users && (
          <div className="flex flex-wrap gap-2">
            {usersData.users.map((u) => (
              <span key={u.id} className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold">
                {u.name} ({u.email}) · <strong className="uppercase text-indigo-600">{u.role}</strong>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Phase 5: Notifications & Billing Integrations */}
      {intData && (
        <div className="glass-panel card-3d rounded-3xl border border-indigo-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                Phase 5 · Notifications &amp; Billing Integrations
              </span>
              <h2 className="mt-1 text-xl font-extrabold text-slate-900">
                Telegram, Web Push, WhatsApp &amp; Razorpay Status
              </h2>
            </div>
            <span className="rounded-xl bg-slate-100 px-3 py-1 text-xs font-bold text-slate-700">
              Tier: {intData.razorpay?.subscription_tier || "starter"}
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-2xl border border-slate-200 bg-white p-3 space-y-2">
              <p className="font-bold text-slate-900">Telegram Alerts</p>
              <p className={intData.telegram?.enabled ? "text-emerald-700 font-semibold" : "text-slate-500"}>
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
            <div className="rounded-2xl border border-slate-200 bg-white p-3 space-y-2">
              <p className="font-bold text-slate-900">Web Push</p>
              <p className={intData.web_push?.enabled ? "text-emerald-700 font-semibold" : "text-slate-500"}>
                {intData.web_push?.enabled ? "Subscribed" : "Not subscribed"}
              </p>
              <button
                type="button"
                onClick={async () => {
                  try {
                    if (intData.web_push?.enabled) {
                      await api.unsubscribeWebPush();
                      setIntMsg("Web Push unsubscribed.");
                    } else {
                      await api.subscribeWebPush({ endpoint: `https://push.camtrack.local/browser/${Date.now()}` });
                      setIntMsg("Web Push endpoint registered.");
                    }
                    qc.invalidateQueries({ queryKey: ["integrationsStatus"] });
                  } catch (err) {
                    setIntMsg(err.message);
                  }
                }}
                className="rounded-lg bg-indigo-50 px-2.5 py-1 font-bold text-indigo-700"
              >
                {intData.web_push?.enabled ? "Unsubscribe" : "Enable Web Push"}
              </button>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-3 space-y-1">
              <p className="font-bold text-slate-900">WhatsApp Cloud API</p>
              <p className={intData.whatsapp?.feature_enabled ? "text-emerald-700 font-semibold" : "text-amber-700 font-semibold"}>
                {intData.whatsapp?.feature_enabled ? "Feature flag ON" : "Disabled (feature-flagged)"}
              </p>
              <p className="text-slate-500">
                Credentials: {intData.whatsapp?.credentials_configured ? "Configured" : "Not set"}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-3 space-y-1">
              <p className="font-bold text-slate-900">Razorpay Sandbox</p>
              <p className={intData.razorpay?.webhook_secret_configured ? "text-emerald-700 font-semibold" : "text-slate-500"}>
                Webhook: {intData.razorpay?.webhook_secret_configured ? "Ready" : "Secret not set"}
              </p>
              <p className="text-slate-500">
                API Keys: {intData.razorpay?.credentials_configured ? "Configured" : "Not set"}
              </p>
            </div>
          </div>
          {intMsg && <p className="text-xs font-semibold text-indigo-700">{intMsg}</p>}
        </div>
      )}

      {/* Open-Source GitHub Hub */}
      <div className="space-y-3">
        <h2 className="text-xl font-extrabold text-slate-900">
          Open-Source Stack ({modules.length} Free Permissive GitHub Repos)
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map((m) => (
            <div key={m.key} className="glass-panel card-3d rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center justify-between text-[11px] font-bold">
                <span className="text-indigo-600">{m.phase}</span>
                <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-emerald-700">{m.license}</span>
              </div>
              <h3 className="mt-2 text-sm font-extrabold text-slate-900">{m.name}</h3>
              <a href={m.url} target="_blank" rel="noreferrer" className="font-mono text-xs text-indigo-600 hover:underline">
                {m.repo} ↗
              </a>
              <p className="mt-1.5 text-xs text-slate-600">{m.description}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
