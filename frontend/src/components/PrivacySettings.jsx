// Phase 12: privacy, security and billing settings.
// - PrivacySettings: what is kept and for how long, a copy of all data, deleting footage, the audit log and closing
//   the account (owner); managers see the summary and the audit log.
// - MfaSettings: authenticator codes for the signed-in person.
// - PlanBillingSettings: the shop's Razorpay subscription (owner). Prices come from the server, never from here.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, clearTokens } from "../api.js";
import { Section } from "./ui.jsx";

const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "–");

function Msg({ children, tone = "ok" }) {
  if (!children) return null;
  const cls = tone === "bad" ? "bg-danger-soft text-danger" : "bg-ok-soft text-ok";
  return <p role={tone === "bad" ? "alert" : "status"} className={`rounded-control px-3 py-2 text-sm font-medium ${cls}`}>{children}</p>;
}

function AuditLog() {
  const [action, setAction] = useState("");
  const [pages, setPages] = useState([]);
  const q = useQuery({ queryKey: ["auditLogs", action], queryFn: () => api.auditLogs(action ? { action } : {}) });
  const older = useMutation({
    mutationFn: (before_id) => api.auditLogs({ before_id, ...(action ? { action } : {}) }),
    onSuccess: (d) => setPages((p) => [...p, d]),
  });
  const rows = [...(q.data?.audit_logs || []), ...pages.flatMap((p) => p.audit_logs)];
  const next = pages.length ? pages[pages.length - 1].next_before_id : q.data?.next_before_id;
  return (
    <div className="space-y-3" data-testid="audit-log">
      <div className="flex flex-wrap items-end gap-2">
        <h3 className="mr-auto font-semibold">Audit log</h3>
        <label className="text-sm" htmlFor="audit-action">Show</label>
        <select id="audit-action" className="input w-auto" value={action}
          onChange={(e) => { setAction(e.target.value); setPages([]); }}>
          <option value="">Everything</option>
          {(q.data?.actions || []).map((a) => <option key={a} value={a}>{a.replaceAll("_", " ").toLowerCase()}</option>)}
        </select>
      </div>
      {q.isLoading ? <p className="text-sm text-ink-muted">Loading…</p> : rows.length === 0 ? (
        <p className="text-sm text-ink-muted">Nothing recorded yet.</p>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {rows.map((r) => (
            <li key={r.id} className="grid gap-1 py-2 sm:grid-cols-[11rem,8rem,1fr]">
              <span className="tabular-nums text-ink-muted">{when(r.created_at)}</span>
              <span className="font-medium">{r.who}</span>
              <span className="break-words"><span className="font-mono text-xs text-ink-muted">{r.action}</span> {r.detail}</span>
            </li>
          ))}
        </ul>
      )}
      {next && (
        <button type="button" className="btn btn-secondary btn-sm" disabled={older.isPending} onClick={() => older.mutate(next)}>
          {older.isPending ? "Loading…" : "Show older"}
        </button>
      )}
    </div>
  );
}

function DeleteFootage() {
  const qc = useQueryClient();
  const cams = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [camera, setCamera] = useState("");
  const [msg, setMsg] = useState(null);
  const del = useMutation({
    mutationFn: () => api.deleteFootage({ start, end, camera_id: camera || null }),
    onSuccess: (d) => {
      setMsg({ tone: "ok", text: `Deleted ${d.deleted_files} file(s) from ${d.events_updated} alert(s).` });
      qc.invalidateQueries({ queryKey: ["privacySummary"] });
      qc.invalidateQueries({ queryKey: ["auditLogs"] });
    },
    onError: (e) => setMsg({ tone: "bad", text: e.message }),
  });
  return (
    <form className="space-y-3" data-testid="delete-footage" onSubmit={(e) => {
      e.preventDefault();
      setMsg(null);
      if (window.confirm("Delete the alert photos and clips in this time window? This cannot be undone.")) del.mutate();
    }}>
      <h3 className="font-semibold">Delete footage on request</h3>
      <p className="text-sm text-ink-soft">For example, when someone asks you to delete pictures of them. The alerts stay (so counts stay right); their photos and clips are deleted. Times are the shop's local time.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div><label className="field-label" htmlFor="del-start">From</label>
          <input id="del-start" type="datetime-local" className="input" value={start} onChange={(e) => setStart(e.target.value)} required /></div>
        <div><label className="field-label" htmlFor="del-end">To</label>
          <input id="del-end" type="datetime-local" className="input" value={end} onChange={(e) => setEnd(e.target.value)} required /></div>
        <div><label className="field-label" htmlFor="del-cam">Camera</label>
          <select id="del-cam" className="input" value={camera} onChange={(e) => setCamera(e.target.value)}>
            <option value="">All cameras</option>
            {(cams.data?.cameras || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select></div>
      </div>
      <Msg tone={msg?.tone}>{msg?.text}</Msg>
      <button type="submit" className="btn btn-danger btn-sm" disabled={del.isPending}>{del.isPending ? "Deleting…" : "Delete footage"}</button>
    </form>
  );
}

function CloseAccount({ shopName }) {
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [msg, setMsg] = useState(null);
  const close = useMutation({
    mutationFn: () => api.closeAccount({ password, confirm_name: name }),
    onSuccess: () => { clearTokens(); window.location.assign("/login"); },
    onError: (e) => setMsg(e.message),
  });
  return (
    <form className="space-y-3 rounded-card border border-danger/30 p-4" data-testid="close-account" onSubmit={(e) => {
      e.preventDefault();
      setMsg(null);
      if (window.confirm("Close this account and delete everything? This cannot be undone.")) close.mutate();
    }}>
      <h3 className="font-semibold text-danger">Close the account</h3>
      <p className="text-sm text-ink-soft">Deletes the shop, every login, every camera setting, alert, report and stored file on this server. Download a copy first if you need one. Recordings on the shop PC are not touched: uninstall CamTrack there to remove them.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className="field-label" htmlFor="close-name">Type the shop name: <span className="font-semibold">{shopName}</span></label>
          <input id="close-name" className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" required /></div>
        <div><label className="field-label" htmlFor="close-pw">Your password</label>
          <input id="close-pw" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required /></div>
      </div>
      <Msg tone="bad">{msg}</Msg>
      <button type="submit" className="btn btn-danger btn-sm" disabled={close.isPending || name !== shopName}>
        {close.isPending ? "Closing…" : "Close account and delete everything"}</button>
    </form>
  );
}

export function PrivacySettings() {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const role = me.data?.user?.role;
  const canSee = role === "owner" || role === "manager";
  const s = useQuery({ queryKey: ["privacySummary"], queryFn: api.privacySummary, enabled: canSee });
  const [exportMsg, setExportMsg] = useState(null);
  const exp = useMutation({
    mutationFn: api.privacyExport,
    onSuccess: (data) => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: `camtrack-data-${data.organization_id}.json` });
      a.click();
      URL.revokeObjectURL(url);
      setExportMsg({ tone: "ok", text: "Downloaded." });
    },
    onError: (e) => setExportMsg({ tone: "bad", text: e.message }),
  });
  if (!canSee) return null;
  const d = s.data;
  return (
    <Section title="Privacy and records" help="What CamTrack keeps about your shop, for how long, and who changed what.">
      <div className="card space-y-6 p-4" data-testid="privacy-settings">
        {d && (
          <div className="space-y-2 text-sm" data-testid="privacy-summary">
            <dl className="grid gap-3 sm:grid-cols-3">
              <div><dt className="text-ink-muted">Alert photos and clips kept</dt><dd className="font-semibold">{d.retention_days} days, then deleted automatically</dd></div>
              <div><dt className="text-ink-muted">Stored on this server now</dt><dd className="font-semibold tabular-nums">{d.stored_files} files · {d.stored_mb} MB</dd></div>
              <div><dt className="text-ink-muted">Face blur on pictures that leave the shop PC</dt><dd className="font-semibold">{d.face_blur_default ? "On (best effort)" : "Off"}</dd></div>
            </dl>
            <p className="text-ink-soft">{d.where} Change the number of days under Recording.</p>
          </div>
        )}
        {role === "owner" && (
          <div className="space-y-2">
            <h3 className="font-semibold">A copy of your data</h3>
            <p className="text-sm text-ink-soft">Every record CamTrack keeps for this shop, as one file. Passwords, keys and secrets are left out.</p>
            <Msg tone={exportMsg?.tone}>{exportMsg?.text}</Msg>
            <button type="button" className="btn btn-secondary btn-sm" disabled={exp.isPending} onClick={() => { setExportMsg(null); exp.mutate(); }}>
              {exp.isPending ? "Preparing…" : "Download my data"}</button>
          </div>
        )}
        {role === "owner" && <DeleteFootage />}
        <AuditLog />
        {role === "owner" && <CloseAccount shopName={me.data?.organization?.name || ""} />}
      </div>
    </Section>
  );
}

export function MfaSettings() {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const on = !!me.data?.user?.mfa_enabled;
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState(null);
  const done = (text) => { setMsg({ tone: "ok", text }); setSetup(null); setCode(""); qc.invalidateQueries({ queryKey: ["me"] }); };
  const fail = (e) => setMsg({ tone: "bad", text: e.message });
  const start = useMutation({ mutationFn: api.mfaSetup, onSuccess: (d) => { setSetup(d); setMsg(null); }, onError: fail });
  const enable = useMutation({ mutationFn: () => api.mfaEnable(code), onSuccess: () => done("Sign-in codes are on."), onError: fail });
  const disable = useMutation({ mutationFn: () => api.mfaDisable(code), onSuccess: () => done("Sign-in codes are off."), onError: fail });
  const codeField = (
    <div className="max-w-[12rem]"><label className="field-label" htmlFor="mfa-code">6-digit code</label>
      <input id="mfa-code" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
        onChange={(e) => setCode(e.target.value.replace(/[^0-9]/g, ""))} /></div>
  );
  return (
    <Section title="Sign-in codes (two-step)" help="Ask for a code from an authenticator app (Google Authenticator, Microsoft Authenticator and others) after the password.">
      <div className="card space-y-3 p-4" data-testid="mfa-settings">
        <p className="text-sm">Status: <span className="font-semibold">{on ? "On" : "Off"}</span></p>
        <Msg tone={msg?.tone}>{msg?.text}</Msg>
        {!on && !setup && <button type="button" className="btn btn-secondary btn-sm" onClick={() => start.mutate()}>Turn on</button>}
        {!on && setup && (
          <div className="grid gap-4 sm:grid-cols-[auto,1fr]">
            <div className="h-40 w-40 rounded-control border border-line bg-white p-2 [&>svg]:h-full [&>svg]:w-full"
              role="img" aria-label="QR code to add CamTrack to your authenticator app" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
            <div className="space-y-2 text-sm">
              <p>Scan this with your authenticator app, or type this key:</p>
              <code className="block break-all font-mono text-xs" translate="no">{setup.secret}</code>
              {codeField}
              <button type="button" className="btn btn-primary btn-sm" disabled={code.length !== 6 || enable.isPending} onClick={() => enable.mutate()}>Confirm and turn on</button>
            </div>
          </div>
        )}
        {on && (
          <div className="flex flex-wrap items-end gap-2">
            {codeField}
            <button type="button" className="btn btn-ghost btn-sm text-danger" disabled={code.length !== 6 || disable.isPending} onClick={() => disable.mutate()}>Turn off</button>
          </div>
        )}
      </div>
    </Section>
  );
}

const PERIOD = { daily: "day", weekly: "week", monthly: "month", yearly: "year" };

export function PlanBillingSettings() {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const isOwner = me.data?.user?.role === "owner";
  const q = useQuery({ queryKey: ["billing"], queryFn: api.billingSubscription, enabled: isOwner });
  const [planKey, setPlanKey] = useState("");
  const [cameras, setCameras] = useState("");
  const [msg, setMsg] = useState(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["billing"] });
  const sub = useMutation({
    mutationFn: () => api.billingSubscribe(planKey || q.data?.plans?.[0]?.key, Number(cameras || q.data?.cameras || 1)),
    onSuccess: (d) => { setMsg({ tone: "ok", text: d.pay_url ? "Subscription created. Pay on Razorpay's page to start it." : "Subscription created." }); refresh(); },
    onError: (e) => setMsg({ tone: "bad", text: e.message }),
  });
  const cancel = useMutation({
    mutationFn: api.billingCancel,
    onSuccess: () => { setMsg({ tone: "ok", text: "Cancelled. Cameras keep working until the end of the paid period." }); refresh(); },
    onError: (e) => setMsg({ tone: "bad", text: e.message }),
  });
  if (!isOwner) return null;
  const d = q.data;
  const s = d?.subscription;
  const running = s && ["created", "authenticated", "active", "pending"].includes(s.status);
  return (
    <Section title="Plan and billing" help="Paid per camera through Razorpay. CamTrack never sees your card or bank details.">
      <div className="card space-y-3 p-4" data-testid="plan-billing">
        <Msg tone={msg?.tone}>{msg?.text}</Msg>
        {s && (
          <p className="text-sm" data-testid="subscription-status">
            Subscription: <span className="font-semibold">{s.status}</span> · {s.quantity} camera(s)
            {s.current_end && <> · paid until {when(s.current_end)}</>}
            {s.status === "created" && s.short_url && <> · <a className="font-semibold text-brand underline" href={s.short_url} target="_blank" rel="noreferrer">Pay on Razorpay</a></>}
          </p>
        )}
        {d && !d.prices_set && <p className="text-sm text-ink-soft">{d.detail}</p>}
        {d && d.prices_set && !running && (
          <div className="flex flex-wrap items-end gap-3">
            <div><label className="field-label" htmlFor="plan-key">Plan</label>
              <select id="plan-key" className="input" value={planKey || d.plans[0].key} onChange={(e) => setPlanKey(e.target.value)}>
                {d.plans.map((p) => <option key={p.key} value={p.key}>{p.name}: ₹{p.inr_per_camera.toLocaleString("en-IN")} per camera per {PERIOD[p.period] || p.period}</option>)}
              </select></div>
            <div className="w-28"><label className="field-label" htmlFor="plan-cams">Cameras</label>
              <input id="plan-cams" type="number" min="1" max="500" className="input" value={cameras || d.cameras || 1} onChange={(e) => setCameras(e.target.value)} /></div>
            <button type="button" className="btn btn-primary btn-sm" disabled={sub.isPending || !d.configured} onClick={() => { setMsg(null); sub.mutate(); }}>Subscribe</button>
          </div>
        )}
        {d && !d.configured && d.prices_set && <p className="text-sm text-ink-soft">Payments are not connected on this server yet.</p>}
        {running && (
          <button type="button" className="btn btn-ghost btn-sm text-danger" disabled={cancel.isPending}
            onClick={() => window.confirm("Cancel the subscription at the end of the paid period?") && cancel.mutate()}>Cancel subscription</button>
        )}
        {d?.test_mode && <p className="text-sm text-ink-muted">Test mode: no real money is charged.</p>}
        <p className="text-sm text-ink-muted">Camera limit: {d?.enforced ? `${d.camera_limit} (you have ${d.cameras})` : "not limited"}</p>
      </div>
    </Section>
  );
}
