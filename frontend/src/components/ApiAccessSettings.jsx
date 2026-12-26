// Phase 11: API keys and webhooks, for the owner. Keys and signing secrets are shown once; CamTrack keeps only a
// fingerprint of each key and an encrypted copy of each signing secret. See docs/API.md for how to use them.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import { Section } from "./ui.jsx";

const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "never");

function ShownOnce({ label, value, onDone }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="rounded-card border border-warn/30 bg-warn-soft p-3 text-sm" role="status" data-testid="shown-once">
      <p className="font-semibold">{label}</p>
      <p className="mt-1">Copy it now. It cannot be shown again.</p>
      <code className="mt-2 block break-all rounded-control bg-surface p-2 font-mono text-xs" translate="no">{value}</code>
      <div className="mt-2 flex gap-2">
        <button type="button" className="btn btn-secondary btn-sm"
          onClick={() => navigator.clipboard?.writeText(value).then(() => setCopied(true), () => setCopied(false))}>
          {copied ? "Copied" : "Copy"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onDone}>I have saved it</button>
      </div>
    </div>
  );
}

export default function ApiAccessSettings() {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const isOwner = me.data?.user?.role === "owner";
  const q = useQuery({ queryKey: ["apiAccess"], queryFn: api.apiAccess, enabled: isOwner });
  const refresh = () => qc.invalidateQueries({ queryKey: ["apiAccess"] });
  const [keyName, setKeyName] = useState("");
  const [scopes, setScopes] = useState(["events:read"]);
  const [hookUrl, setHookUrl] = useState("");
  const [hookSev, setHookSev] = useState("medium");
  const [shown, setShown] = useState(null);
  const makeKey = useMutation({
    mutationFn: () => api.createApiKey({ name: keyName, scopes }),
    onSuccess: (d) => { setShown({ label: `API key "${d.key.name}"`, value: d.secret }); setKeyName(""); refresh(); },
  });
  const revoke = useMutation({ mutationFn: (id) => api.revokeApiKey(id), onSuccess: refresh });
  const makeHook = useMutation({
    mutationFn: () => api.createWebhook({ url: hookUrl, min_severity: hookSev }),
    onSuccess: (d) => { setShown({ label: `Signing secret for ${d.webhook.url}`, value: d.secret }); setHookUrl(""); refresh(); },
  });
  const delHook = useMutation({ mutationFn: (id) => api.deleteWebhook(id), onSuccess: refresh });
  const test = useMutation({ mutationFn: (id) => api.testWebhook(id), onSettled: refresh });
  if (!isOwner) return null;
  const d = q.data;
  return (
    <Section title="API and webhooks" help="Let other software read your events, or get each event sent to it as it happens. Read-only; never camera passwords, number plates or footage.">
      <div className="card space-y-5 p-4" data-testid="api-access">
        {shown && <ShownOnce {...shown} onDone={() => setShown(null)} />}

        <div className="space-y-3">
          <h3 className="font-semibold">API keys</h3>
          {d?.keys?.length ? (
            <ul className="divide-y divide-line text-sm">
              {d.keys.map((k) => (
                <li key={k.id} className="flex flex-wrap items-center justify-between gap-2 py-2" data-testid="api-key">
                  <span><b>{k.name}</b> <code className="font-mono text-xs" translate="no">{k.prefix}…</code>
                    {" · "}{k.scopes.join(", ")}{" · "}last used {when(k.last_used_at)}{k.revoked && " · revoked"}</span>
                  {!k.revoked && <button type="button" className="btn btn-ghost btn-sm text-danger" onClick={() => window.confirm(`Revoke the key “${k.name}”? Apps using it stop working at once.`) && revoke.mutate(k.id)}>Revoke</button>}
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-ink-muted">No API keys yet.</p>}
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); makeKey.mutate(); }}>
            <label className="field-label" htmlFor="key-name">Name of the app that will use it
              <input id="key-name" className="input mt-1" value={keyName} onChange={(e) => setKeyName(e.target.value)} maxLength={80} required /></label>
            <fieldset className="flex flex-wrap gap-x-4">
              <legend className="field-label">It may read</legend>
              {Object.entries(d?.scopes || {}).map(([s, help]) => (
                <label key={s} className="flex min-h-touch items-center gap-2 text-sm" title={help}>
                  <input type="checkbox" checked={scopes.includes(s)}
                    onChange={(e) => setScopes(e.target.checked ? [...scopes, s] : scopes.filter((x) => x !== s))} />
                  {help}</label>
              ))}
            </fieldset>
            <button type="submit" className="btn btn-primary btn-sm" disabled={makeKey.isPending || !scopes.length}>Create key</button>
            {makeKey.isError && <p role="alert" className="text-sm text-danger">{makeKey.error.message}</p>}
          </form>
        </div>

        <div className="space-y-3 border-t border-line pt-4">
          <h3 className="font-semibold">Webhooks</h3>
          {d?.webhooks?.length ? (
            <ul className="divide-y divide-line text-sm">
              {d.webhooks.map((h) => (
                <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2" data-testid="webhook">
                  <span className="break-all"><code className="font-mono text-xs" translate="no">{h.url}</code> · {h.min_severity} and above</span>
                  <span className="flex gap-2">
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => test.mutate(h.id)} disabled={test.isPending}>Send a test</button>
                    <button type="button" className="btn btn-ghost btn-sm text-danger" onClick={() => window.confirm("Remove this webhook? CamTrack stops sending events to it.") && delHook.mutate(h.id)}>Remove</button>
                  </span>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-ink-muted">No webhooks yet.</p>}
          {test.data && (
            <p role="status" className={`text-sm ${test.data.delivery.status === "delivered" ? "text-ok" : "text-danger"}`} data-testid="webhook-test-result">
              {test.data.delivery.status === "delivered" ? `Test delivered (answer ${test.data.delivery.last_status_code}).`
                : `Test not delivered: ${test.data.delivery.last_error}`}</p>
          )}
          <form className="grid items-end gap-2 sm:grid-cols-[1fr_auto_auto]" onSubmit={(e) => { e.preventDefault(); makeHook.mutate(); }}>
            <label className="field-label" htmlFor="hook-url">Address (https://…)
              <input id="hook-url" type="url" className="input mt-1" value={hookUrl} onChange={(e) => setHookUrl(e.target.value)}
                placeholder="https://example.com/camtrack" spellCheck={false} required /></label>
            <label className="field-label" htmlFor="hook-sev">Send events of
              <select id="hook-sev" className="input mt-1" value={hookSev} onChange={(e) => setHookSev(e.target.value)}>
                <option value="low">Any severity</option><option value="medium">Medium and above</option>
                <option value="high">High and above</option><option value="critical">Critical only</option>
              </select></label>
            <button type="submit" className="btn btn-primary btn-sm" disabled={makeHook.isPending}>Add webhook</button>
          </form>
          {makeHook.isError && <p role="alert" className="text-sm text-danger">{makeHook.error.message}</p>}
          {d?.deliveries?.length > 0 && (
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Recent webhook deliveries">
              <table className="w-full text-left text-xs">
                <thead className="text-ink-muted"><tr><th scope="col" className="p-2">When</th><th scope="col" className="p-2">What</th>
                  <th scope="col" className="p-2">Result</th><th scope="col" className="p-2">Tries</th></tr></thead>
                <tbody>{d.deliveries.map((x) => (
                  <tr key={x.id} className="border-t border-line" data-testid="webhook-delivery">
                    <td className="p-2">{when(x.created_at)}</td>
                    <td className="p-2">{x.kind === "test" ? "Test" : `Event ${x.event_id}`}</td>
                    <td className="p-2">{x.status}{x.last_status_code ? ` (${x.last_status_code})` : ""}{x.last_error ? ` · ${x.last_error}` : ""}</td>
                    <td className="p-2 tabular-nums">{x.attempts}</td>
                  </tr>))}</tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}
