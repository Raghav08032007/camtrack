import React, { useMemo, useState } from "react";
import { PageHeader } from "../components/ui.jsx";
import { useLang } from "../i18n/index.jsx";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import { useAssistant } from "../components/AssistantPanel.jsx";

const SEVERITIES = ["low", "medium", "high", "critical"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const CHANNEL_NAME = { telegram: "Telegram", email: "Email", web_push: "Browser" };
const REASON = {
  cooldown: "cool-down",
  quiet_hours: "quiet hours",
  below_channel_minimum: "below channel minimum",
  already_sent_by_rule: "sent by another rule",
  no_channel: "no channel set up",
};
const STATUS_STYLE = {
  REAL: "bg-emerald-100 text-emerald-800",
  BETA: "bg-sky-100 text-sky-800",
  EXPERIMENTAL: "bg-amber-100 text-amber-800",
  "NOT A DETECTION": "bg-slate-100 text-slate-600",
};
const EMPTY_RULE = {
  name: "",
  event_types: [],
  camera_ids: [],
  min_severity: "medium",
  schedule: {},
  min_count: 1,
  window_minutes: 10,
  field: null,
  field_min: null,
  cooldown_seconds: 300,
  channel_ids: [],
  send_in_quiet_hours: false,
  enabled: true,
};

function ruleSummary(rule, labels, cameras, channels) {
  const types = rule.event_types.includes("*") ? "Every kind of event" : rule.event_types.map((t) => labels[t] || t).join(", ");
  const cams = rule.camera_ids.length ? rule.camera_ids.map((id) => cameras[id] || `Camera ${id}`).join(", ") : "all cameras";
  const s = rule.schedule || {};
  const when = s.start
    ? `${(s.days?.length ? s.days : [0, 1, 2, 3, 4, 5, 6]).map((d) => DAYS[d]).join(" ")} ${s.start}–${s.end}`
    : "any time";
  const count = rule.min_count > 1 ? ` · ${rule.min_count} within ${rule.window_minutes} min` : "";
  const field = rule.field ? ` · ${rule.field} ≥ ${rule.field_min}` : "";
  const cool = rule.cooldown_seconds ? ` · then quiet ${Math.round(rule.cooldown_seconds / 60)} min per camera` : "";
  const to = rule.channel_ids.length ? rule.channel_ids.map((id) => CHANNEL_NAME[channels[id]] || id).join(", ") : "every channel";
  return `${types} · ${cams} · ${rule.min_severity} and above · ${when}${count}${field}${cool} → ${to}`;
}

export default function AlertsPage() {
  const { t } = useLang();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(null); // rule object (id null = new)
  const [message, setMessage] = useState("");

  const catalogueQ = useQuery({ queryKey: ["metricCatalogue"], queryFn: api.metricCatalogue, staleTime: 300000 });
  const rulesQ = useQuery({ queryKey: ["alertRules"], queryFn: api.listAlertRules });
  const statsQ = useQuery({ queryKey: ["alertRuleStats"], queryFn: () => api.alertRuleStats(7), refetchInterval: 30000 });
  const channelsQ = useQuery({ queryKey: ["alertChannels"], queryFn: api.listAlertChannels });
  const deliveriesQ = useQuery({ queryKey: ["alertDeliveries"], queryFn: () => api.alertDeliveries(30), refetchInterval: 15000 });
  const camsQ = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const baselineQ = useQuery({ queryKey: ["ruleBaselines"], queryFn: () => api.ruleBaselines(7), refetchInterval: 60000 });
  const organizeQ = useQuery({ queryKey: ["ruleOrganize"], queryFn: api.ruleOrganize });
  const changesQ = useQuery({ queryKey: ["ruleChanges"], queryFn: () => api.ruleChanges(10) });
  const assistant = useAssistant();

  const metrics = catalogueQ.data?.metrics || [];
  const labels = useMemo(() => Object.fromEntries(metrics.map((m) => [m.id, m.label])), [metrics]);
  const cameras = camsQ.data?.cameras || [];
  const camNames = useMemo(() => Object.fromEntries(cameras.map((c) => [c.id, c.name])), [cameras]);
  const channels = channelsQ.data?.channels || [];
  const chanTypes = useMemo(() => Object.fromEntries(channels.map((c) => [c.id, c.type])), [channels]);
  const stats = useMemo(() => Object.fromEntries((statsQ.data?.rules || []).map((s) => [s.rule_id, s])), [statsQ.data]);
  const trend = useMemo(() => Object.fromEntries((baselineQ.data?.rules || []).map((r) => [r.rule_id, r])), [baselineQ.data]);
  const issues = organizeQ.data?.issues || {};
  const rules = rulesQ.data?.rules || [];
  const groups = useMemo(() => {
    const byId = Object.fromEntries(rules.map((r) => [r.id, r]));
    const listed = (organizeQ.data?.groups || []).map((g) => ({ name: g.name, rules: g.rule_ids.map((id) => byId[id]).filter(Boolean) }));
    const seen = new Set(listed.flatMap((g) => g.rules.map((r) => r.id)));
    const rest = rules.filter((r) => !seen.has(r.id));
    return rest.length ? [...listed, { name: listed.length ? "Other" : "", rules: rest }] : listed;
  }, [rules, organizeQ.data]);

  const refresh = () => ["alertRules", "alertRuleStats", "ruleBaselines", "ruleOrganize", "ruleChanges"]
    .forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const undo = useMutation({
    mutationFn: (id) => api.undoRuleChange(id),
    onSuccess: () => { setMessage("Undone."); refresh(); },
    onError: (e) => setMessage(e.message),
  });
  const save = useMutation({
    mutationFn: (rule) => (rule.id ? api.updateAlertRule(rule.id, rule) : api.createAlertRule(rule)),
    onSuccess: () => {
      setEditing(null);
      setMessage("Rule saved.");
      refresh();
    },
  });
  const toggle = useMutation({ mutationFn: (rule) => api.updateAlertRule(rule.id, { enabled: !rule.enabled }), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id) => api.deleteAlertRule(id), onSuccess: () => { setMessage("Rule deleted. You can undo this under Recent changes."); refresh(); } });
  const testChannel = useMutation({
    mutationFn: (id) => api.testAlertChannel(id),
    onSuccess: (r) => setMessage(r.sent ? "Test message accepted by the channel. Check your phone." : `Not sent: ${r.delivery?.error}`),
    onError: (e) => setMessage(`Not sent: ${e.message}`),
  });

  const readyChannels = channels.filter((c) => c.enabled && c.ready);

  return (
    <div className="space-y-6">
      <div>
        <PageHeader title={t("nav.rules")} subtitle={t("rules.subtitle")} />
        {message && <p className="rounded-control bg-brand-soft px-3 py-2 text-sm text-ink" role="status">{message}</p>}
      </div>

      <section aria-labelledby="channels-h" className="rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="channels-h" className="text-base font-bold text-slate-900">Where alerts go</h3>
          <Link to="/settings" className="text-sm font-bold text-indigo-700 hover:underline">Set up channels in Settings</Link>
        </div>
        {channels.length === 0 && (
          <p className="mt-2 text-sm text-amber-800">No channel yet: alerts are saved in Events but nobody is told. Add Telegram, email or this browser in Settings.</p>
        )}
        <ul className="mt-3 grid gap-3 sm:grid-cols-3">
          {channels.map((c) => (
            <li key={c.id} className="rounded-card border border-slate-200 p-4">
              <p className="font-bold text-slate-900">{CHANNEL_NAME[c.type] || c.type}</p>
              <p className={`text-sm ${c.enabled && c.ready ? "text-emerald-700" : "text-slate-600"}`}>
                {!c.enabled ? "Turned off" : c.ready ? `Ready · ${c.min_severity} and above` : c.why_not}
              </p>
              {c.type === "email" && c.config_json?.to?.length > 0 && <p className="text-xs text-slate-600">{c.config_json.to.join(", ")}</p>}
              {c.type === "web_push" && <p className="text-xs text-slate-600">{c.config_json?.browsers || 0} browser(s)</p>}
              {c.enabled && c.ready && (
                <button onClick={() => testChannel.mutate(c.id)} disabled={testChannel.isPending}
                  className="mt-2 rounded-lg border border-slate-300 px-3 py-1 text-xs font-bold text-slate-700 hover:bg-slate-50">
                  Send a test
                </button>
              )}
            </li>
          ))}
        </ul>
        {channelsQ.data?.server && (
          <p className="mt-3 text-xs text-slate-600">
            WhatsApp: {channelsQ.data.server.whatsapp_note}
          </p>
        )}
      </section>

      <section aria-labelledby="rules-h" className="rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="rules-h" className="text-base font-bold text-slate-900">Your rules</h3>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => assistant.open()} className="btn btn-secondary btn-sm" data-testid="rules-ask">
              Describe a rule in your words
            </button>
            <button onClick={() => setEditing({ ...EMPTY_RULE })} className="rounded-control bg-indigo-600 px-4 py-2 text-sm font-bold text-white hover:bg-indigo-700">
              New rule
            </button>
          </div>
        </div>
        <p className="mt-1 text-xs text-slate-600">Last 7 days. “False alarms per camera a day” counts alerts you marked as false alarm.</p>
        <div className="mt-3 space-y-5" data-testid="rule-list">
          {groups.map((g) => (
          <div key={g.name || "all"}>
          {g.name && <h4 className="mb-2 text-sm font-semibold text-ink-soft">{g.name} <span className="font-normal">({g.rules.length})</span></h4>}
          <ul className="space-y-3">
          {g.rules.map((rule) => {
            const st = stats[rule.id];
            const tr = trend[rule.id];
            return (
              <li key={rule.id} className={`rounded-card border p-4 ${rule.enabled ? "border-slate-200" : "border-dashed border-slate-300 opacity-70"}`}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-bold text-slate-900">{rule.name}{rule.is_default && <span className="ml-2 text-xs font-semibold text-slate-600">(starter rule)</span>}</p>
                    <p className="text-sm text-slate-600">{ruleSummary(rule, labels, camNames, chanTypes)}</p>
                    {rule.send_in_quiet_hours && <p className="text-xs text-indigo-700">Also sends during quiet hours</p>}
                    {tr && <p className="mt-1 text-xs text-ink-soft" data-testid="rule-trend">Matching events, last 7 days: {tr.text}</p>}
                    {(issues[rule.id] || []).map((w, i) => (
                      <p key={i} className="mt-1 rounded-control bg-warn-soft px-2 py-1 text-xs text-ink" data-testid="rule-issue">{w.text}</p>
                    ))}
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => toggle.mutate(rule)} className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-bold text-slate-700" aria-pressed={rule.enabled}>
                      {rule.enabled ? "On" : "Off"}
                    </button>
                    <button onClick={() => setEditing({ ...EMPTY_RULE, ...rule })} className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-bold text-slate-700">Edit</button>
                    <button onClick={() => window.confirm(`Delete the rule “${rule.name}”?`) && remove.mutate(rule.id)}
                      className="rounded-lg border border-rose-200 px-3 py-1 text-xs font-bold text-rose-700">Delete</button>
                  </div>
                </div>
                {st && (
                  <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
                    <Stat label="Alerts sent" value={st.messages_sent} />
                    <Stat label="Correct / false alarm" value={`${st.useful} / ${st.false_alarm}`} hint={st.unrated ? `${st.unrated} not rated` : ""} />
                    <Stat label="False alarms per camera a day" value={st.false_alarms_per_camera_per_day} />
                    <Stat label="Held back" value={Object.values(st.held_back).reduce((a, b) => a + b, 0)}
                      hint={Object.entries(st.held_back).map(([k, v]) => `${REASON[k] || k} ${v}`).join(", ")} />
                    <Stat label="Event → phone (median)"
                      value={Object.entries(st.latency_s).map(([ch, v]) => `${CHANNEL_NAME[ch] || ch} ${v.median}s`).join(", ") || "—"} />
                  </dl>
                )}
              </li>
            );
          })}
          </ul>
          </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="changes-h" className="rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <h3 id="changes-h" className="text-base font-bold text-slate-900">Recent changes</h3>
        <p className="mt-1 text-xs text-slate-600">Every change to a rule, by you or by the assistant after you pressed Save. Undo puts the rule back.</p>
        {(changesQ.data?.changes || []).length === 0 && <p className="mt-2 text-sm text-slate-600">No changes yet.</p>}
        <ul className="mt-3 divide-y divide-slate-100" data-testid="rule-changes">
          {(changesQ.data?.changes || []).map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <div className="min-w-0">
                <p className="text-slate-900">
                  <span className="font-semibold">{CHANGE_WORD[c.action] || c.action}</span> “{c.rule_name}”
                  {c.source === "assistant" && <span className="ml-1 text-xs text-slate-600">(assistant)</span>}
                  {c.source === "undo" && <span className="ml-1 text-xs text-slate-600">(undo)</span>}
                </p>
                <p className="text-xs text-slate-600">
                  <time dateTime={c.created_at}>{new Date(c.created_at).toLocaleString()}</time>
                  {c.request_text && <> · “{c.request_text}”</>}
                </p>
              </div>
              {c.undone_by ? <span className="text-xs text-slate-600">Undone</span> : c.source !== "undo" && (
                <button type="button" className="btn btn-sm btn-secondary" disabled={undo.isPending}
                  onClick={() => undo.mutate(c.id)}>Undo</button>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="log-h" className="rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <h3 id="log-h" className="text-base font-bold text-slate-900">Recent messages</h3>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-600">
              <tr><th className="py-1 pr-3">When</th><th className="pr-3">What</th><th className="pr-3">Rule</th><th className="pr-3">Channel</th><th>Result</th></tr>
            </thead>
            <tbody data-testid="delivery-log">
              {(deliveriesQ.data?.deliveries || []).map((d) => (
                <tr key={d.id} className="border-t border-slate-100">
                  <td className="py-1 pr-3 text-slate-600"><time dateTime={d.created_at}>{new Date(d.created_at).toLocaleString()}</time></td>
                  <td className="pr-3">{d.event_id ? <Link to={`/events?event=${d.event_id}`} className="font-semibold text-indigo-700 hover:underline">Event {d.event_id}</Link> : d.kind}</td>
                  <td className="pr-3 text-slate-600">{d.rule_name || "—"}</td>
                  <td className="pr-3">{CHANNEL_NAME[d.channel_type] || "—"}</td>
                  <td className={d.status === "sent" ? "text-emerald-700" : d.status === "failed" ? "text-rose-700" : "text-slate-600"}>
                    {d.status === "sent" ? `sent${d.latency_s != null ? ` in ${d.latency_s.toFixed(1)} s` : ""}` :
                      d.status === "suppressed" ? `held back (${REASON[d.reason] || d.reason})` :
                        d.status === "failed" ? `failed: ${d.error}` : "sending…"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="cat-h" className="rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <h3 id="cat-h" className="text-base font-bold text-slate-900">What CamTrack can measure</h3>
        <p className="mt-1 text-xs text-slate-600">The accuracy status comes from our own tests. EXPERIMENTAL means it has not yet passed a test on real cameras.</p>
        <ul className="mt-3 grid gap-2 md:grid-cols-2">
          {metrics.map((m) => (
            <li key={m.id} className="rounded-control border border-slate-100 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-900">{m.label}</span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${STATUS_STYLE[m.accuracy_status] || "bg-slate-100 text-slate-700"}`}>{m.accuracy_status}</span>
              </div>
              <p className="mt-1 text-xs text-slate-600">{m.definition}</p>
            </li>
          ))}
        </ul>
      </section>

      {editing && (
        <RuleEditor rule={editing} metrics={metrics} cameras={cameras} channels={readyChannels}
          error={save.error?.message} saving={save.isPending}
          onCancel={() => { setEditing(null); save.reset(); }} onSave={(r) => save.mutate(r)} />
      )}
    </div>
  );
}

const CHANGE_WORD = { create: "Added", update: "Changed", delete: "Deleted" };

function Stat({ label, value, hint }) {
  return (
    <div className="rounded-control bg-slate-50 p-2">
      <dt className="text-slate-600">{label}</dt>
      <dd className="font-bold text-slate-900">{value}</dd>
      {hint && <dd className="text-xs text-slate-600">{hint}</dd>}
    </div>
  );
}

function toggleIn(list, value) {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

function RuleEditor({ rule, metrics, cameras, channels, error, saving, onCancel, onSave }) {
  const [r, setR] = useState(rule);
  const allTypes = r.event_types.includes("*");
  const fields = useMemo(() => {
    const chosen = allTypes ? [] : metrics.filter((m) => r.event_types.includes(m.id));
    const out = {};
    chosen.forEach((m) => (m.fields || []).forEach((f) => { out[f.id] = f; }));
    return Object.values(out);
  }, [metrics, r.event_types, allTypes]);
  const hasSchedule = Boolean(r.schedule?.start);
  const set = (patch) => setR((cur) => ({ ...cur, ...patch }));

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Edit alert rule">
      <form className="max-h-[92vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-card bg-white p-6 shadow-float"
        onSubmit={(e) => { e.preventDefault(); onSave(r); }}>
        <h3 className="text-lg font-bold text-slate-900">{r.id ? "Edit rule" : "New rule"}</h3>

        <label className="block text-sm font-bold text-slate-700">Name
          <input value={r.name} onChange={(e) => set({ name: e.target.value })} required maxLength={120}
            placeholder="e.g. Back door after closing" className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal" />
        </label>

        <fieldset>
          <legend className="text-sm font-bold text-slate-700">Which events</legend>
          <label className="mt-1 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={allTypes} onChange={() => set({ event_types: allTypes ? [] : ["*"], field: null, field_min: null })} />
            Every kind of event
          </label>
          {!allTypes && (
            <div className="mt-1 grid gap-1 sm:grid-cols-2">
              {metrics.filter((m) => m.id !== "test_alert").map((m) => (
                <label key={m.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={r.event_types.includes(m.id)} onChange={() => set({ event_types: toggleIn(r.event_types, m.id), field: null, field_min: null })} />
                  {m.label}
                  {m.accuracy_status !== "REAL" && <span className="text-xs font-bold text-amber-700">{m.accuracy_status}</span>}
                </label>
              ))}
            </div>
          )}
        </fieldset>

        <fieldset>
          <legend className="text-sm font-bold text-slate-700">Which cameras <span className="font-normal text-slate-600">(none ticked = all)</span></legend>
          <div className="mt-1 grid gap-1 sm:grid-cols-3">
            {cameras.map((c) => (
              <label key={c.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={r.camera_ids.includes(c.id)} onChange={() => set({ camera_ids: toggleIn(r.camera_ids, c.id) })} />
                {c.name}
              </label>
            ))}
          </div>
        </fieldset>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-bold text-slate-700">How serious, at least
            <select value={r.min_severity} onChange={(e) => set({ min_severity: e.target.value })} className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal">
              {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label className="block text-sm font-bold text-slate-700">After an alert, stay quiet for (minutes, per camera)
            <input type="number" min={0} max={1440} value={Math.round(r.cooldown_seconds / 60)}
              onChange={(e) => set({ cooldown_seconds: Math.max(0, Number(e.target.value) || 0) * 60 })}
              className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal" />
          </label>
        </div>

        <fieldset>
          <legend className="text-sm font-bold text-slate-700">When</legend>
          <label className="mt-1 flex items-center gap-2 text-sm">
            <input type="radio" checked={!hasSchedule} onChange={() => set({ schedule: {} })} /> Any time
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" checked={hasSchedule} onChange={() => set({ schedule: { days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", end: "06:00" } })} /> Only on these days and times (shop time)
          </label>
          {hasSchedule && (
            <div className="mt-2 space-y-2 pl-6">
              <div className="flex flex-wrap gap-2">
                {DAYS.map((d, i) => (
                  <label key={d} className="flex items-center gap-1 text-sm">
                    <input type="checkbox" checked={(r.schedule.days || []).includes(i)} onChange={() => set({ schedule: { ...r.schedule, days: toggleIn(r.schedule.days || [], i).sort() } })} />{d}
                  </label>
                ))}
              </div>
              <div className="flex items-center gap-2 text-sm">
                from <input type="time" value={r.schedule.start} onChange={(e) => set({ schedule: { ...r.schedule, start: e.target.value } })} className="rounded-lg border border-slate-300 px-2 py-1" />
                to <input type="time" value={r.schedule.end === "24:00" ? "23:59" : r.schedule.end} onChange={(e) => set({ schedule: { ...r.schedule, end: e.target.value } })} className="rounded-lg border border-slate-300 px-2 py-1" />
                <span className="text-xs text-slate-600">An end before the start runs past midnight.</span>
              </div>
            </div>
          )}
        </fieldset>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-bold text-slate-700">Only if it happens at least (times)
            <input type="number" min={1} max={1000} value={r.min_count} onChange={(e) => set({ min_count: Math.max(1, Number(e.target.value) || 1) })}
              className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal" />
          </label>
          <label className="block text-sm font-bold text-slate-700">within (minutes)
            <input type="number" min={1} max={1440} value={r.window_minutes} onChange={(e) => set({ window_minutes: Math.max(1, Number(e.target.value) || 1) })}
              className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal" />
          </label>
        </div>

        {fields.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm font-bold text-slate-700">And a measured value
              <select value={r.field || ""} onChange={(e) => set({ field: e.target.value || null, field_min: e.target.value ? (r.field_min ?? 1) : null })}
                className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal">
                <option value="">(no condition)</option>
                {fields.map((f) => <option key={f.id} value={f.id}>{f.label} ({f.unit})</option>)}
              </select>
            </label>
            {r.field && (
              <label className="block text-sm font-bold text-slate-700">is at least
                <input type="number" step="any" value={r.field_min ?? ""} onChange={(e) => set({ field_min: e.target.value === "" ? null : Number(e.target.value) })}
                  className="mt-1 w-full rounded-control border border-slate-300 px-3 py-2 font-normal" />
              </label>
            )}
          </div>
        )}

        <fieldset>
          <legend className="text-sm font-bold text-slate-700">Send to <span className="font-normal text-slate-600">(none ticked = every channel)</span></legend>
          {channels.length === 0 && <p className="text-sm text-amber-800">No channel is ready yet. Set one up in Settings.</p>}
          <div className="mt-1 flex flex-wrap gap-3">
            {channels.map((c) => (
              <label key={c.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={r.channel_ids.includes(c.id)} onChange={() => set({ channel_ids: toggleIn(r.channel_ids, c.id) })} />
                {CHANNEL_NAME[c.type] || c.type}
              </label>
            ))}
          </div>
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={r.send_in_quiet_hours} onChange={() => set({ send_in_quiet_hours: !r.send_in_quiet_hours })} />
            Send even during quiet hours
          </label>
        </fieldset>

        {error && <p className="rounded-control bg-rose-50 px-3 py-2 text-sm text-rose-800" role="alert">{error}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCancel} className="rounded-control border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700">Cancel</button>
          <button type="submit" disabled={saving || (!allTypes && r.event_types.length === 0)} className="rounded-control bg-indigo-600 px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
            {saving ? "Saving…" : "Save rule"}
          </button>
        </div>
      </form>
    </div>
  );
}
