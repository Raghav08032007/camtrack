import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api.js";
import { PageHeader, LabsBadge } from "../components/ui.jsx";
import { useAssistant } from "../components/AssistantPanel.jsx";

const valueText = (v) => typeof v === "object" ? JSON.stringify(v) : String(v ?? "Not available");
const errorText = (q) => q.error?.message || "Could not load this information.";

function ProfileForm({ data, canEdit }) {
  const qc = useQueryClient();
  const [type, setType] = useState(data.business_type || "");
  const [goals, setGoals] = useState(data.profile.goals || []);
  const [views, setViews] = useState(data.profile.camera_views || {});
  useEffect(() => setType(data.business_type || ""), [data.business_type]);
  const save = useMutation({ mutationFn: () => api.saveAdvisorProfile({ business_type: type || null, goals,
    camera_views: Object.fromEntries(Object.entries(views).filter(([name, value]) => value && data.options.cameras.filter((x) => x === name).length === 1)) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["advisor"] }); qc.invalidateQueries({ queryKey: ["me"] }); } });
  return <form className="card space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
    <h2 className="section-title">Your business</h2>
    {!canEdit && <p className="text-sm text-ink-soft">Only an owner or manager can edit this setup.</p>}
    <fieldset disabled={!canEdit || save.isPending} className="space-y-4">
      <label className="block text-sm font-medium">Business type
        <select aria-label="Business type" className="input mt-1" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">Choose a business type</option>
          {data.options.business_types.map((b) => <option key={b.key} value={b.key}>{b.name}</option>)}
        </select>
      </label>
      <fieldset className="space-y-2"><legend className="font-medium text-sm">What matters to you?</legend>
        <div className="grid gap-2 sm:grid-cols-2">{data.options.goals.map((g) => <label key={g.key} className="flex min-h-touch items-center gap-2 rounded-control border border-line px-3 text-sm">
          <input type="checkbox" checked={goals.includes(g.key)} onChange={(e) => setGoals((prev) => e.target.checked ? [...prev, g.key] : prev.filter((x) => x !== g.key))} />{g.label}
        </label>)}</div>
      </fieldset>
      <fieldset className="space-y-2"><legend className="font-medium text-sm">What does each camera see?</legend>
        {!data.options.cameras.length && <p className="text-sm text-ink-soft">No cameras yet. <Link to="/sites" className="text-brand underline">Add a camera</Link> to configure its view.</p>}
        {data.options.cameras.map((name, i) => <label key={`${name}-${i}`} className="grid gap-1 text-sm sm:grid-cols-2 sm:items-center">{name}
          <select aria-label={name} className="input" value={views[name] || ""} disabled={data.options.cameras.filter((x) => x === name).length > 1} onChange={(e) => setViews((old) => ({ ...old, [name]: e.target.value }))}>
            <option value="">{data.options.cameras.filter((x) => x === name).length > 1 ? "Rename duplicate cameras first" : "Not specified"}</option>
            {data.options.views.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
          </select></label>)}
      </fieldset>
      <button type="submit" className="btn btn-primary" disabled={!canEdit || save.isPending}> {save.isPending ? "Saving..." : "Save business setup"}</button>
    </fieldset>
    {save.isError && <p role="alert" className="text-sm text-danger">{errorText(save)}</p>}
    {save.isSuccess && <p role="status" className="text-sm text-ink-soft">Business setup saved. Suggestions updated from your goals.</p>}
  </form>;
}

function SuggestionCard({ item, canEdit }) {
  const { open } = useAssistant();
  return <article className="card space-y-3 p-4" data-testid="advisor-suggestion">
    <div className="flex flex-wrap items-center gap-2"><span className="badge">{item.basis === "data" ? "From your data" : "Setup recommendation"}</span><span className="text-xs text-ink-muted capitalize">{item.kind}</span></div>
    <h3 className="font-semibold">{item.title}</h3>
    <p className="text-sm text-ink-soft">{item.text}</p>
    {item.evidence?.length > 0 && <details className="rounded-control border border-line p-3" data-testid="advisor-evidence">
      <summary className="cursor-pointer text-sm font-medium">Evidence behind this suggestion</summary>
      <dl className="mt-2 space-y-2 text-sm">{item.evidence.map((e, i) => <div key={i} className="grid grid-cols-[1fr_auto] gap-2">
        <dt>{e.href ? <Link className="text-brand underline" to={e.href}>{e.label}</Link> : e.label}</dt><dd className="text-right font-semibold tabular-nums">{valueText(e.value)}</dd>
      </div>)}</dl>
      <details className="mt-2 text-xs text-ink-muted"><summary className="cursor-pointer">Calculation filters</summary><ul className="mt-2 space-y-1">{item.evidence.map((e, i) => <li key={i} className="break-words">{e.label}: {valueText(e.query)}</li>)}</ul></details>
      <p className="mt-2 text-xs text-ink-muted">Counts are recorded camera events, not verified unique people or transactions.</p>
    </details>}
    <div className="flex flex-wrap gap-2">
      {item.link && <Link className="btn btn-secondary" to={item.link.href}>{item.link.label}</Link>}
      {item.draft_text && canEdit && <button type="button" className="btn btn-secondary" onClick={() => open({ question: item.draft_text })}>Draft this rule</button>}
    </div>
  </article>;
}

function PackDetail({ selected, canEdit }) {
  const qc = useQueryClient();
  const pv = useQuery({ queryKey: ["advisor", "pack", selected], queryFn: () => api.advisorPack(selected) });
  const [confirmedToken, setConfirmedToken] = useState(null);
  const apply = useMutation({ mutationFn: () => api.applyAdvisorPack(selected, pv.data.preview_token), onSuccess: () => {
    setConfirmedToken(null); qc.invalidateQueries({ queryKey: ["advisor"] }); qc.invalidateQueries({ queryKey: ["me"] });
    qc.invalidateQueries({ queryKey: ["alertRules"] }); qc.invalidateQueries({ queryKey: ["ruleChanges"] });
  }, onError: () => { setConfirmedToken(null); pv.refetch(); } });
  if (pv.isLoading) return <p role="status">Loading pack preview...</p>;
  if (pv.isError) return <p role="alert">{errorText(pv)}</p>;
  const pack = pv.data;
  const ready = pack.rules.filter((r) => r.status === "add").length;
  const list = (title, items) => items?.length > 0 && <div><h3 className="font-semibold">{title}</h3><ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-ink-soft">{items.map((v, i) => <li key={i}>{v}</li>)}</ul></div>;
  return <div className="space-y-4" data-testid="pack-preview">
    <h3 className="text-lg font-semibold">{pack.name}</h3>
    <p className="text-sm text-ink-soft">Preview only. Rules that need opening hours or matching zones are skipped. Every added rule can be undone on the Rules page.</p>
    <div className="space-y-2">{pack.rules.map((r) => <div key={r.key} className="rounded-control border border-line p-3">
      <div className="flex flex-wrap justify-between gap-2"><span className="font-medium text-sm">{r.name}</span><span className="badge">{r.status === "add" ? "Ready to add" : "Skipped"}</span></div>
      <p className="mt-1 text-sm text-ink-soft">{r.why}</p>
      {r.scope?.length > 0 && <p className="text-xs text-ink-muted">Scope: {r.scope.join(", ")}</p>}
      {r.reason && <p className="text-sm text-ink-muted">{r.reason}</p>}
      <p className="mt-1 text-xs text-ink-muted">{r.metrics.map((m) => `${m.label}: ${m.accuracy_status}`).join(" | ")}</p>
    </div>)}</div>
    <div><h3 className="font-semibold">Camera zones</h3><ul className="mt-1 space-y-1 text-sm">{pack.zones.map((z) => <li key={z.name}>{z.drawn ? "Configured" : "Needs setup"} — {z.name}: {z.why}</li>)}</ul><Link to="/sites" className="text-sm text-brand underline">Configure camera zones</Link></div>
    {list("Metrics to watch", pack.watch.map((m) => `${m.label} (${m.accuracy_status})`))}
    {list("Camera placement", pack.placement)}{list("Owner checklist", pack.checklist)}{list("Privacy checklist", pack.privacy)}{list("Not supported by this pack", pack.not_included)}
    {canEdit && ready > 0 && <div className="space-y-3 rounded-control border border-line p-3">
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={confirmedToken === pack.preview_token} onChange={(e) => setConfirmedToken(e.target.checked ? pack.preview_token : null)} />I reviewed the preview and want to add these {ready} rules and set this business type.</label>
      <button type="button" disabled={confirmedToken !== pack.preview_token || apply.isPending || pv.isFetching} className="btn btn-primary" onClick={() => apply.mutate()}>{apply.isPending ? "Adding rules..." : "Apply business pack"}</button>
    </div>}
    {ready === 0 && <p className="text-sm text-ink-soft">No additional rules are ready. Check the skipped reasons above.</p>}
    {apply.isError && <p role="alert" className="text-sm text-danger">{errorText(apply)}</p>}
    {apply.isSuccess && <p role="status" className="text-sm font-medium">Added {apply.data.created.length} rules. {apply.data.skipped.length} skipped. <Link to="/rules" className="text-brand underline">Review or undo on Rules</Link>.</p>}
  </div>;
}

function BusinessPacks({ defaultType, canEdit }) {
  const packs = useQuery({ queryKey: ["advisor", "packs"], queryFn: api.advisorPacks });
  const [selected, setSelected] = useState(null);
  const key = selected || defaultType || packs.data?.packs?.[0]?.key;
  return <section id="pack" className="card space-y-4 p-4 sm:p-5" aria-labelledby="pack-heading">
    <h2 id="pack-heading" className="section-title">Industry packs</h2>
    {packs.isLoading ? <p role="status">Loading packs...</p> : packs.isError ? <p role="alert">{errorText(packs)}</p> : <>
      <label className="block text-sm font-medium">Choose an industry<select aria-label="Choose an industry" className="input mt-1" value={key || ""} onChange={(e) => setSelected(e.target.value)}>{packs.data.packs.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select></label>
      {key && <PackDetail key={key} selected={key} canEdit={canEdit} />}
    </>}
  </section>;
}

export default function SuggestionsPage() {
  const { hash } = useLocation();
  useEffect(() => { if (hash === "#pack") document.getElementById("pack")?.scrollIntoView({ block: "start" }); }, [hash]);
  const [days, setDays] = useState(14);
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const canEdit = ["owner", "manager"].includes(me.data?.user?.role);
  const profile = useQuery({ queryKey: ["advisor", "profile"], queryFn: api.advisorProfile });
  const sug = useQuery({ queryKey: ["advisor", "suggestions", days], queryFn: () => api.advisorSuggestions(days) });
  return <div className="space-y-6">
    <PageHeader title="Business advisor" subtitle="Recommendations based on your setup and stored camera events. Review them before changing your monitoring rules." labs />
    <div className="space-y-3">
      {profile.isLoading ? <p role="status">Loading business setup...</p> : profile.isError ? <p role="alert">{errorText(profile)}</p> : <ProfileForm data={profile.data} canEdit={canEdit} />}
    </div>
    <section aria-labelledby="suggestions-heading" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 id="suggestions-heading" className="section-title">Recommended actions</h2><label className="flex items-center gap-2 text-sm">Look back <select className="input w-auto" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 14, 30, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label><button className="btn btn-secondary" type="button" onClick={() => sug.refetch()} disabled={sug.isFetching}>Refresh</button></div>
      <p className="text-xs text-ink-muted"> <LabsBadge /> Camera accuracy is not yet validated for live production use. Counts refer to detected events; they do not establish employee efficiency, customer churn, order completion or safety compliance.</p>
      {sug.isLoading ? <p role="status">Checking your data...</p> : sug.isError ? <p role="alert">{errorText(sug)} <button className="btn btn-secondary" onClick={() => sug.refetch()}>Retry</button></p> : <>
        <p className="text-sm text-ink-muted">Analysed {sug.data.event_count} stored events from {new Date(sug.data.period_start).toLocaleString()} to {new Date(sug.data.generated_at).toLocaleString()}</p>
        {sug.data.dropped_uncited > 0 && <p role="status" className="text-sm text-ink-soft">Some recommendations were withheld because their evidence could not be verified.</p>}
        {sug.data.suggestions.length ? <div className="grid gap-3 xl:grid-cols-2">{sug.data.suggestions.map((item) => <SuggestionCard key={item.id} item={item} canEdit={canEdit} />)}</div> : <p className="card p-4 text-sm text-ink-soft">No suggestions from the available data yet. Check again after more events are recorded.</p>}
      </>}
    </section>
    <BusinessPacks defaultType={profile.data?.business_type} canEdit={canEdit} />
  </div>;
}
