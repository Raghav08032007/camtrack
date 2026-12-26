import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";

// Time zones offered first; any IANA name typed by the owner is also accepted (the server checks it).
export const COMMON_ZONES = [
  "Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Asia/Colombo", "Asia/Kathmandu", "Asia/Dhaka",
  "Europe/London", "Europe/Berlin", "America/New_York", "America/Los_Angeles", "Australia/Sydney", "UTC",
];

const field = "rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs";

export function TelegramGuide({ onPick }) {
  const [state, setState] = useState({ busy: false, chats: null, msg: "" });
  async function find() {
    setState({ busy: true, chats: null, msg: "" });
    try {
      const r = await api.findTelegramChat();
      setState({ busy: false, chats: r.chats, msg: r.hint || "" });
    } catch (e) {
      setState({ busy: false, chats: null, msg: e.message });
    }
  }
  return (
    <details className="rounded-control border border-slate-200 bg-white p-3 text-xs text-slate-700">
      <summary className="cursor-pointer font-bold text-indigo-700">How to connect Telegram (about 2 minutes)</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>In Telegram, open <b>@BotFather</b>, send <code>/newbot</code>, and choose a name. BotFather replies with a token like <code>123456:ABC…</code>.</li>
        <li>Paste that token into “Bot token” here and press Save. It is stored encrypted and never shown again.</li>
        <li>Open your new bot in Telegram and press <b>Start</b> (or send it any message). For a group, add the bot to the group and send a message there.</li>
        <li>Press the button below, choose your chat, then Save again.</li>
      </ol>
      <button type="button" onClick={find} disabled={state.busy} className="mt-2 rounded-lg bg-indigo-50 px-3 py-1 font-bold text-indigo-700">
        {state.busy ? "Looking…" : "Find my chat ID"}
      </button>
      {state.msg && <p className="mt-2 text-slate-600" role="status">{state.msg}</p>}
      {state.chats?.length > 0 && (
        <ul className="mt-2 space-y-1">
          {state.chats.map((c) => (
            <li key={c.chat_id}>
              <button type="button" onClick={() => onPick(c.chat_id)} className="rounded-lg border border-slate-300 px-2 py-1 hover:bg-slate-50">
                Use {c.name} ({c.type}, {c.chat_id})
              </button>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}

export function EmailAlerts() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["alertChannels"], queryFn: api.listAlertChannels });
  const ch = (data?.channels || []).find((c) => c.type === "email");
  const [to, setTo] = useState("");
  const [sev, setSev] = useState("medium");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (ch) {
      setTo((ch.config_json?.to || []).join(", "));
      setSev(ch.min_severity || "medium");
    }
  }, [ch?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function save(e) {
    e.preventDefault();
    try {
      const r = await api.saveEmailChannel({ to, min_severity: sev });
      setMsg(r.channel.ready ? "Saved. Email alerts are on." : `Saved. ${r.channel.why_not}.`);
      qc.invalidateQueries({ queryKey: ["alertChannels"] });
    } catch (err) {
      setMsg(err.message);
    }
  }
  return (
    <form onSubmit={save} className="rounded-card border border-slate-200 p-6 space-y-3" aria-labelledby="email-h">
      <h2 id="email-h" className="text-xl font-bold text-slate-900">Email alerts</h2>
      <p className="text-xs text-slate-600">Each alert email has the photo and the clip attached (clips over 15 MB are left out; open them in CamTrack).</p>
      {data?.server && !data.server.email && (
        <p className="rounded-control bg-amber-50 px-3 py-2 text-xs text-amber-800">Email sending is not set up on this CamTrack server yet, so addresses are saved but nothing is sent.</p>
      )}
      <div className="grid gap-3 sm:grid-cols-[1fr_auto_auto]">
        <input value={to} onChange={(e) => setTo(e.target.value)} placeholder="owner@shop.in, manager@shop.in" aria-label="Email addresses" className={field} />
        <select value={sev} onChange={(e) => setSev(e.target.value)} aria-label="Minimum severity for email" className={field}>
          <option value="low">Min: Low</option><option value="medium">Min: Medium</option><option value="high">Min: High</option><option value="critical">Min: Critical</option>
        </select>
        <button type="submit" className="rounded-control bg-indigo-600 px-4 py-2 text-xs font-bold text-white">Save email</button>
      </div>
      {msg && <p className="text-xs text-slate-700" role="status">{msg}</p>}
    </form>
  );
}

function keyBytes(base64url) {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

export function BrowserAlerts() {
  const qc = useQueryClient();
  const supported = typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const [sub, setSub] = useState(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!supported) return;
    navigator.serviceWorker.getRegistration().then((reg) => reg?.pushManager.getSubscription()).then((s) => setSub(s || null)).catch(() => {});
  }, [supported]);

  async function turnOn() {
    setBusy(true);
    setMsg("");
    try {
      const { public_key: key } = await api.pushPublicKey();
      const perm = await Notification.requestPermission();
      if (perm !== "granted") throw new Error("Notifications are blocked for this site. Allow them in the browser's site settings.");
      const reg = (await navigator.serviceWorker.getRegistration()) || (await navigator.serviceWorker.register("/sw.js"));
      await navigator.serviceWorker.ready;
      const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
      await api.addPushSubscription(s.toJSON());
      setSub(s);
      setMsg("This browser will now show CamTrack alerts.");
      qc.invalidateQueries({ queryKey: ["alertChannels"] });
      qc.invalidateQueries({ queryKey: ["integrationsStatus"] });
    } catch (e) {
      setMsg(e.reasonCode === "NO_VAPID" ? "Browser alerts are not set up on this CamTrack server yet." : e.message);
    } finally {
      setBusy(false);
    }
  }
  async function turnOff() {
    setBusy(true);
    try {
      if (sub) {
        await api.removePushSubscription(sub.endpoint);
        await sub.unsubscribe();
      }
      setSub(null);
      setMsg("This browser will no longer show alerts.");
      qc.invalidateQueries({ queryKey: ["alertChannels"] });
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="rounded-card border border-slate-200 bg-white p-3 space-y-2 text-xs">
      <p className="font-bold text-slate-900">Alerts in this browser</p>
      {!supported ? (
        <p className="text-slate-600">This browser cannot receive alerts. On iPhone, add CamTrack to the Home Screen first.</p>
      ) : (
        <>
          <p className={sub ? "font-semibold text-emerald-700" : "text-slate-600"}>{sub ? "On for this browser" : "Off for this browser"}</p>
          <button type="button" onClick={sub ? turnOff : turnOn} disabled={busy} className="rounded-lg bg-indigo-50 px-2.5 py-1 font-bold text-indigo-700">
            {busy ? "…" : sub ? "Turn off" : "Turn on"}
          </button>
        </>
      )}
      {msg && <p className="text-slate-600" role="status">{msg}</p>}
    </div>
  );
}
