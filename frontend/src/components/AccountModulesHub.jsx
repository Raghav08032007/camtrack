import React, { useCallback, useEffect, useState } from "react";
import { createInstallerQr, fetchAccount, sendTestAlert, toggleModule, updateAccount } from "../api.js";

const LICENSE_BADGE = {
  MIT: "bg-emerald-50 text-emerald-700 border-emerald-200",
  "Apache-2.0": "bg-sky-50 text-sky-700 border-sky-200",
  "LGPL-3.0": "bg-violet-50 text-violet-700 border-violet-200",
  "MIT / Apache-2.0": "bg-teal-50 text-teal-700 border-teal-200",
};

export default function AccountModulesHub() {
  const [account, setAccount] = useState(null);
  const [modules, setModules] = useState([]);
  const [phaseFilter, setPhaseFilter] = useState("ALL");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");
  const [telegramToken, setTelegramToken] = useState("");
  const [installerName, setInstallerName] = useState("Ravi CCTV Partner");
  const [qrData, setQrData] = useState(null);

  const load = useCallback(async () => {
    const res = await fetchAccount();
    setAccount(res.account);
    setModules(res.modules || []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSaveAccount(e) {
    e.preventDefault();
    setSaving(true);
    setSavedMsg("");
    try {
      const payload = { ...account };
      if (telegramToken.trim()) {
        payload.telegram_bot_token = telegramToken.trim();
      }
      const res = await updateAccount(payload);
      setAccount(res.account);
      setTelegramToken("");
      setSavedMsg("Account & privacy settings saved!");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(key, nextVal) {
    const res = await toggleModule(key, nextVal);
    setModules(res.modules || []);
  }

  async function handleGenerateQr() {
    const res = await createInstallerQr(installerName, window.location.origin);
    setQrData(res);
  }

  const phases = ["ALL", ...Array.from(new Set(modules.map((m) => m.phase)))];
  const visibleModules =
    phaseFilter === "ALL" ? modules : modules.filter((m) => m.phase === phaseFilter);

  return (
    <div className="space-y-8 animate-slide-up">
      {/* Account & Privacy Settings */}
      {account && (
        <form
          onSubmit={handleSaveAccount}
          className="glass-panel card-3d rounded-3xl border border-slate-200 p-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-xl font-extrabold text-slate-900">Account &amp; Privacy Settings</h2>
              <p className="text-sm text-slate-500">
                Vertical pack, regional language, DPDP auto-blur, and encrypted alert channels.
              </p>
            </div>
            <button
              type="submit"
              disabled={saving}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-bold text-white shadow-md shadow-indigo-500/25"
            >
              {saving ? "Saving..." : "Save Settings"}
            </button>
          </div>

          {savedMsg && (
            <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-bold text-emerald-700">
              {savedMsg}
            </div>
          )}

          <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="block text-xs font-bold text-slate-700">Business Name</label>
              <input
                type="text"
                value={account.business_name}
                onChange={(e) => setAccount({ ...account, business_name: e.target.value })}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">Vertical Pack</label>
              <select
                value={account.business_type}
                onChange={(e) => setAccount({ ...account, business_type: e.target.value })}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              >
                <option value="retail">Retail / Pharmacy / Jewellery</option>
                <option value="restaurant">Restaurant / Cafe / Kitchen</option>
                <option value="factory">Factory / Workshop</option>
                <option value="warehouse">Warehouse / Godown</option>
                <option value="clinic">Clinic / Hospital</option>
                <option value="school">School / Hostel</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">Report Language</label>
              <select
                value={account.language}
                onChange={(e) => setAccount({ ...account, language: e.target.value })}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              >
                <option value="en">English</option>
                <option value="ta">Tamil (தமிழ்)</option>
                <option value="hi">Hindi (हिन्दी)</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">Retention (Days)</label>
              <input
                type="number"
                min={1}
                max={90}
                value={account.retention_days}
                onChange={(e) => setAccount({ ...account, retention_days: Number(e.target.value) })}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-bold text-slate-700">Telegram Chat ID</label>
              <input
                type="text"
                value={account.telegram_chat_id}
                onChange={(e) => setAccount({ ...account, telegram_chat_id: e.target.value })}
                placeholder="e.g. 123456789"
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-700">
                Telegram Bot Token{" "}
                {account.telegram_bot_configured && (
                  <span className="text-emerald-600">(encrypted &amp; saved)</span>
                )}
              </label>
              <input
                type="password"
                value={telegramToken}
                onChange={(e) => setTelegramToken(e.target.value)}
                placeholder="Leave blank to keep existing"
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-700">Webhook URL (n8n / Sheets)</label>
              <input
                type="url"
                value={account.webhook_url}
                onChange={(e) => setAccount({ ...account, webhook_url: e.target.value })}
                placeholder="https://..."
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex cursor-pointer items-center gap-2.5 text-sm font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={account.privacy_blur_default}
                onChange={(e) => setAccount({ ...account, privacy_blur_default: e.target.checked })}
                className="h-4 w-4 rounded accent-indigo-600"
              />
              Privacy by default: auto-blur faces locally on snapshots and events
            </label>
            <button
              type="button"
              onClick={async () => {
                try {
                  const res = await sendTestAlert();
                  setSavedMsg(res.detail);
                } catch (err) {
                  setSavedMsg(err.message);
                }
              }}
              className="btn-3d rounded-xl border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
            >
              Send Test Alert
            </button>
          </div>
        </form>
      )}

      {/* One-QR Installer Onboarding */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">One-QR Installer Onboarding</h2>
            <p className="text-sm text-slate-500">
              Generate a scannable onboarding QR so local CCTV dealers can add cameras and hand over the account.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={installerName}
              onChange={(e) => setInstallerName(e.target.value)}
              placeholder="Installer / Partner Name"
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
            />
            <button
              type="button"
              onClick={handleGenerateQr}
              className="btn-3d rounded-xl bg-gradient-to-r from-fuchsia-600 to-indigo-600 px-4 py-2 text-sm font-bold text-white shadow-md"
            >
              Generate Onboarding QR
            </button>
          </div>
        </div>

        {qrData && (
          <div className="mt-5 flex flex-wrap items-center gap-6 rounded-2xl border border-indigo-100 bg-indigo-50/50 p-4">
            <div
              className="h-36 w-36 shrink-0 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm [&>svg]:h-full [&>svg]:w-full"
              dangerouslySetInnerHTML={{ __html: qrData.qr_svg }}
            />
            <div className="space-y-2 text-xs">
              <p className="font-bold text-slate-800">Installer: {qrData.installer.installer_name}</p>
              <p className="break-all font-mono text-indigo-700">{qrData.onboarding_url}</p>
              <ul className="space-y-1 text-slate-600">
                {qrData.checklist.map((step, idx) => (
                  <li key={idx}>{step}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>

      {/* Open-Source GitHub Repositories Hub */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-extrabold text-slate-900">
              Open-Source Stack &amp; GitHub Modules ({modules.filter((m) => m.enabled).length}/{modules.length} active)
            </h2>
            <p className="text-sm text-slate-500">
              100% free, commercial-safe (MIT / Apache-2.0 / LGPL), zero-exfiltration open-source repositories wired
              into your account.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {phases.map((p) => (
              <button
                key={p}
                onClick={() => setPhaseFilter(p)}
                className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                  phaseFilter === p
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {visibleModules.map((mod) => (
            <div
              key={mod.key}
              className={`glass-panel card-3d flex flex-col justify-between rounded-2xl border p-5 ${
                mod.enabled ? "border-indigo-200" : "border-slate-200 opacity-85"
              }`}
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                    {mod.phase} · {mod.category}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-bold ${
                      LICENSE_BADGE[mod.license] || "bg-slate-50 text-slate-700 border-slate-200"
                    }`}
                  >
                    {mod.license}
                  </span>
                </div>

                <h3 className="mt-3 text-base font-extrabold text-slate-900">{mod.name}</h3>
                <a
                  href={mod.url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-0.5 inline-block font-mono text-xs font-semibold text-indigo-600 hover:underline"
                >
                  {mod.repo} ↗
                </a>
                <p className="mt-2 text-xs leading-relaxed text-slate-600">{mod.description}</p>
                <p className="mt-2 rounded-lg bg-emerald-50/80 px-2.5 py-1.5 text-[11px] font-semibold text-emerald-800">
                  🔒 {mod.security_note}
                </p>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
                <span className="text-xs font-bold text-slate-500">
                  {mod.enabled ? "Enabled in Account" : "Available"}
                </span>
                <button
                  type="button"
                  onClick={() => handleToggle(mod.key, !mod.enabled)}
                  className={`btn-3d rounded-xl px-3.5 py-1.5 text-xs font-bold ${
                    mod.enabled
                      ? "bg-emerald-600 text-white shadow-sm shadow-emerald-500/20"
                      : "border border-slate-200 bg-white text-slate-700 hover:bg-indigo-50"
                  }`}
                >
                  {mod.enabled ? "Active ✓" : "Enable"}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
