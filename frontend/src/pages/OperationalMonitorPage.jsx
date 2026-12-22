import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api.js";

const field = "w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm";
const display = (v, suffix = "") => v == null ? "—" : `${v}${suffix}`;
const options = { restaurant: "Restaurant / café", retail: "Retail / showroom", industrial: "Factory / warehouse" };

export default function OperationalMonitorPage() {
  const qc = useQueryClient();
  const [orderFile, setOrderFile] = useState(null);
  const [camera, setCamera] = useState("");
  const [requirement, setRequirement] = useState("");
  const [metric, setMetric] = useState("longest_wait_seconds");
  const [threshold, setThreshold] = useState(120);
  const [cooldown, setCooldown] = useState(120);
  const {data: cams, error: camError} = useQuery({queryKey:["cameras"], queryFn:api.listCameras});
  const {data: me} = useQuery({queryKey:["me"], queryFn:api.me});
  const {data: config, error: configError} = useQuery({queryKey:["operational-rules"], queryFn:api.operationalRules});
  const cameras = cams?.cameras || [];
  const selected = camera || cameras[0]?.id || "";
  const {data: summary, error: summaryError, isFetching} = useQuery({queryKey:["operational-summary",selected], queryFn:()=>api.operationalSummary(selected),enabled:!!selected,refetchInterval:10000});
  const {data: coreMetrics} = useQuery({queryKey:["operational-metrics",selected], queryFn:()=>api.operationalMetrics(selected),enabled:!!selected,refetchInterval:10000});
  const {data: correlation} = useQuery({queryKey:["operational-correlation",selected], queryFn:()=>api.operationalCorrelation(selected),enabled:!!selected,refetchInterval:15000});
  const {data: tuning} = useQuery({queryKey:["operational-tuning",selected], queryFn:()=>api.operationalRuleTuning(selected),enabled:!!selected,refetchInterval:20000});
  const tuningByRule = Object.fromEntries((tuning?.suggestions || []).map((s) => [s.rule_id, s]));
  const [proposalMsg, setProposalMsg] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [chatMessages, setChatMessages] = useState([
    {
      role: "assistant",
      text: "Hi! Tell me what you want this camera to watch for (for example: 'Alert me when customers wait longer than 2 minutes' or 'Notify if queue has more than 3 people'). I'll turn it into a live monitoring rule.",
    },
  ]);
  const save = useMutation({mutationFn: api.createOperationalRule, onSuccess:()=>{setRequirement("");setProposalMsg("");qc.invalidateQueries({queryKey:["operational-rules"]});}});
  const sampleRun = useMutation({
    mutationFn: () => api.runOperationalSample(selected, true),
    onSuccess: () => {
      qc.invalidateQueries({queryKey:["operational-summary"]});
      qc.invalidateQueries({queryKey:["operational-metrics"]});
      qc.invalidateQueries({queryKey:["operational-rules"]});
      qc.invalidateQueries({queryKey:["operational-correlation"]});
    },
  });
  const chatPropose = useMutation({
    mutationFn: (text) => api.proposeOperationalRule(text),
    onSuccess: (p, text) => {
      setMetric(p.metric);
      setThreshold(p.threshold);
      setCooldown(p.cooldown_seconds || 300);
      setRequirement(text);
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: `Got it! I mapped that to **${p.metric_label} ≥ ${p.threshold} ${p.unit}** (cooldown ${p.cooldown_seconds || 300}s).`,
          proposal: p,
        },
      ]);
    },
    onError: (err) => {
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: err.message || "I couldn't map that to a supported camera KPI. Try asking about queue length, wait time, uncovered counter, or walk-aways.",
          rejected: true,
        },
      ]);
    },
  });
  const propose = useMutation({
    mutationFn: () => api.proposeOperationalRule(requirement),
    onSuccess: (p) => {
      if (p.supported) {
        setMetric(p.metric);
        setThreshold(p.threshold);
        setCooldown(p.cooldown_seconds || 300);
        setProposalMsg(`Mapped to ${p.metric_label} ≥ ${p.threshold} ${p.unit}`);
      }
    },
  });
  const importOrders = useMutation({mutationFn:api.importDeliveredOrders,onSuccess:()=>{qc.invalidateQueries({queryKey:["operational-summary"]});qc.invalidateQueries({queryKey:["operational-correlation"]});}});
  const remove = useMutation({mutationFn: api.deleteOperationalRule,onSuccess:()=>qc.invalidateQueries({queryKey:["operational-rules"]})});
  const latest = summary?.latest;
  const zones = summary?.zone_types || [];
  const ready = ["queue","service","exit"].every(t=>zones.filter(z=>z===t).length===1);
  const business = me?.organization?.business_type;
  const metrics = config?.metrics || {};
  const error = camError || configError || summaryError || save.error || propose.error || remove.error || importOrders.error;
  return <div className="space-y-6">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-xs font-semibold text-indigo-700">{options[business] || "Business operations"}</p><h2 className="text-3xl font-extrabold text-slate-900">Live service monitor</h2><p className="mt-1 text-sm text-slate-600">Anonymous service-flow observations, measurable owner requirements and rule alerts.</p></div>
      <div className="w-full sm:w-64"><label className="text-xs font-semibold" htmlFor="service-camera">Camera</label><select id="service-camera" className={field} value={selected} onChange={e=>setCamera(e.target.value)}><option value="">Choose camera</option>{cameras.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
    </div>
    {error && <p role="alert" className="rounded-xl bg-rose-50 p-3 text-sm text-rose-800">{error.message}</p>}
    {!selected ? <div className="glass-panel rounded-2xl p-6">Add a camera to start. <Link to="/cameras/new" className="font-bold text-indigo-700">Connect camera</Link></div> : <section className="glass-panel rounded-2xl p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">Camera setup &amp; data health</h3><div className="flex flex-wrap items-center gap-3"><button type="button" disabled={sampleRun.isPending} onClick={()=>sampleRun.mutate()} className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white disabled:opacity-40">{sampleRun.isPending ? "Running ONNX + ByteTrack…" : "Run Sample Video (samples/test.mp4)"}</button><Link to={`/cameras/${selected}/zones`} className="text-sm font-bold text-indigo-700">Configure zones →</Link></div></div>
      {sampleRun.data && <p className="rounded-xl bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800">Processed {sampleRun.data.frames_processed} frames ({sampleRun.data.model}): {sampleRun.data.detections_total} detections, {sampleRun.data.tracks_total} tracks, {sampleRun.data.observations_recorded} observations, {sampleRun.data.alerts_created} rule alerts.</p>}
      {sampleRun.error && <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800">{sampleRun.error.message}</p>}
      <p className="text-sm text-slate-600">Draw one non-overlapping waiting area, guest service area and exit area, all in the same view. Add a staff-only counter zone for coverage. Restart the edge agent after zone changes.</p>
      <div className="flex flex-wrap gap-2">{["queue","service","exit","counter"].map(z=><span key={z} className={`rounded-lg px-3 py-1 text-xs font-semibold ${zones.includes(z)?"bg-emerald-100 text-emerald-800":"bg-slate-100 text-slate-600"}`}>{z}: {zones.filter(x=>x===z).length}</span>)}</div>
      <p className="text-sm font-medium">{summary?.status === "receiving_observations" ? "Receiving model-backed observations" : summary?.status === "stale" ? "Observations stale — current metrics unavailable" : "Waiting for model-backed observations"}{isFetching ? " · Refreshing" : ""}</p>
      {summary?.last_observation_at && <p className="text-xs text-slate-500">Last sample: {new Date(summary.last_observation_at).toLocaleString()}</p>}
    </section>}
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[["Currently waiting",latest?.queue_depth],["Longest current wait",latest?.longest_wait_seconds," s"],["People in staff zone",latest?.counter_zone_people],["Service-zone journeys (24h)",summary?.service_zone_journeys],["Potential missed journeys (24h)",summary?.potential_missed_journeys],["Unresolved journeys (24h)",summary?.unresolved_journeys],["Potential missed-service share",summary?.potential_missed_service_pct,"%"],["Average observed wait",summary?.average_wait_seconds," s"]].map(([label,value,suffix])=><div key={label} className="glass-panel rounded-2xl border border-slate-200 p-4"><p className="text-xs font-semibold text-slate-600">{label}</p><p className="mt-2 text-3xl font-bold text-slate-900">{display(value,suffix)}</p></div>)}</div>
    {coreMetrics && <section className="glass-panel rounded-2xl p-5 space-y-3" aria-label="Core Detection and Traffic Metrics">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">Core detection &amp; traffic metrics (24h)</h3><span className="text-xs text-slate-500">Total core events: {coreMetrics.total_core_events}</span></div>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6 text-xs">
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Entries (In)</p><p className="mt-1 text-2xl font-bold text-slate-900">{coreMetrics.in_count}</p></div>
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Exits (Out)</p><p className="mt-1 text-2xl font-bold text-slate-900">{coreMetrics.out_count}</p></div>
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Net Occupancy</p><p className="mt-1 text-2xl font-bold text-indigo-700">{coreMetrics.net_occupancy}</p></div>
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Peak Hour</p><p className="mt-1 text-2xl font-bold text-slate-900">{coreMetrics.peak_hour !== null ? `${String(coreMetrics.peak_hour).padStart(2,"0")}:00` : "—"}</p></div>
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Intrusion / After-hrs</p><p className="mt-1 text-2xl font-bold text-rose-700">{(coreMetrics.counts_by_type?.intrusion || 0) + (coreMetrics.counts_by_type?.after_hours || 0)}</p></div>
        <div className="rounded-xl bg-slate-50 p-3"><p className="text-slate-600">Loitering / Gate</p><p className="mt-1 text-2xl font-bold text-amber-700">{(coreMetrics.counts_by_type?.loitering || 0) + (coreMetrics.counts_by_type?.vehicle_gate || 0)}</p></div>
      </div>
    </section>}
    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">These are experimental camera estimates, not verified orders, employee scores or customer churn. Missed-service share uses only resolved tracked journeys; lost tracks are excluded. Order delivery is reported separately from imported POS/KDS records; repeat-customer churn needs CRM data.</div>
    <section className="glass-panel rounded-2xl p-5 space-y-3">
      <h3 className="font-bold">Confirmed business transactions · site-wide, 24 hours</h3>
      <div className="grid gap-3 sm:grid-cols-2"><div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-600">Delivered orders in imported records</p><p className="text-2xl font-bold">{display(summary?.orders_delivered)}</p></div><div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-600">Average accepted → delivered</p><p className="text-2xl font-bold">{display(summary?.order_delivery_seconds," s")}</p></div></div>
      <p className="text-xs text-slate-600">{summary?.pos_last_import_at?`CSV last imported: ${new Date(summary.pos_last_import_at).toLocaleString()} (not a live POS connection)`:"No order records imported."} Import a POS/KDS export with columns <code>order_id,accepted_at,delivered_at</code> and ISO timestamps including time zones. No customer names needed.</p>
      <div className="flex flex-wrap gap-3 items-center"><input type="file" accept=".csv,text/csv" aria-label="Order CSV" onChange={e=>setOrderFile(e.target.files?.[0]||null)} className="text-sm"/><button className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-bold text-white disabled:opacity-40" disabled={!orderFile||!summary?.site_id||importOrders.isPending} onClick={async()=>{const csv_text=await orderFile.text();importOrders.mutate({site_id:summary.site_id,csv_text});}}>Import order records</button>{importOrders.data&&<span className="text-xs font-semibold text-emerald-700">{importOrders.data.imported_orders} records imported</span>}</div>
      {correlation && <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2"><h4 className="text-sm font-bold text-slate-900">POS/KDS Order vs. Counter Activity Correlation</h4><span className="text-xs text-slate-500">Tolerance ±{correlation.tolerance_seconds}s · {correlation.window_hours}h</span></div>
        <div className="grid gap-3 sm:grid-cols-3 text-xs"><div className="rounded-lg bg-white p-2.5 border border-slate-200"><span className="text-slate-500">Total orders</span><p className="text-lg font-bold text-slate-900">{correlation.total_orders}</p></div><div className="rounded-lg bg-white p-2.5 border border-emerald-200"><span className="text-emerald-700">Counter-matched</span><p className="text-lg font-bold text-emerald-800">{correlation.matched_count}</p></div><div className="rounded-lg bg-white p-2.5 border border-amber-200"><span className="text-amber-700">Needs human review</span><p className="text-lg font-bold text-amber-800">{correlation.needs_review_count}</p></div></div>
        <p className="text-xs text-slate-500">{correlation.note}</p>
        {!!correlation.needs_review_orders?.length && <div className="space-y-1">{correlation.needs_review_orders.slice(0,5).map(o=><div key={o.order_id} className="flex justify-between text-xs rounded bg-amber-50 px-2.5 py-1.5 text-amber-900"><span>Order {o.order_id}</span><span>{new Date(o.delivered_at).toLocaleTimeString()} · counter: {o.counter_people ?? "no sample"}</span></div>)}</div>}
      </div>}
    </section>
    <div className="grid gap-5 lg:grid-cols-2">
      <section className="glass-panel rounded-2xl p-5 space-y-3 lg:col-span-2" aria-label="Requirement Assistant Chatbot">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div><h3 className="font-bold text-slate-900">Owner Requirement Chatbot</h3><p className="text-xs text-slate-500">Describe what you want monitored in plain language, activate the rule, and run the sample camera pipeline.</p></div>
          <div className="flex flex-wrap gap-1.5">
            {["Alert me when customers wait longer than 2 minutes", "Notify if queue has more than 3 people waiting", "Alert when no staff are at the counter", "Track when a customer walks away"].map((q) => (
              <button key={q} type="button" onClick={() => setChatInput(q)} className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-indigo-50">{q}</button>
            ))}
          </div>
        </div>
        <div className="max-h-64 space-y-2 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-3">
          {chatMessages.map((m, i) => (
            <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-xl rounded-2xl px-3.5 py-2 text-xs space-y-2 ${m.role === "user" ? "bg-indigo-600 text-white" : m.rejected ? "bg-rose-50 border border-rose-200 text-rose-900" : "bg-white border border-slate-200 text-slate-800"}`}>
                <p>{m.text}</p>
                {m.proposal && selected && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={!ready || save.isPending}
                      onClick={() => save.mutate({ camera_id: Number(selected), requirement: m.proposal.requirement, metric: m.proposal.metric, threshold: Number(m.proposal.threshold), cooldown_seconds: Number(m.proposal.cooldown_seconds || 300) })}
                      className="rounded-lg bg-indigo-700 px-3 py-1 text-[11px] font-bold text-white disabled:opacity-40"
                    >
                      Activate Rule on Camera
                    </button>
                    {!ready && (
                      <button type="button" disabled={sampleRun.isPending} onClick={() => sampleRun.mutate()} className="rounded-lg bg-emerald-600 px-3 py-1 text-[11px] font-bold text-white disabled:opacity-40">
                        Setup Sample Zones &amp; Run Video
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const text = chatInput.trim();
            if (!text || chatPropose.isPending) return;
            setChatMessages((prev) => [...prev, { role: "user", text }]);
            setChatInput("");
            chatPropose.mutate(text);
          }}
        >
          <input
            type="text"
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            placeholder="Type a requirement (e.g. Alert me when customers wait longer than 90 seconds)..."
            className={field}
          />
          <button type="submit" disabled={!chatInput.trim() || chatPropose.isPending} className="rounded-xl bg-indigo-700 px-4 py-2 text-xs font-bold text-white disabled:opacity-40">
            {chatPropose.isPending ? "Thinking…" : "Send"}
          </button>
        </form>
      </section>
      <form className="glass-panel rounded-2xl p-5 space-y-3" onSubmit={e=>{e.preventDefault();save.mutate({camera_id:Number(selected),requirement,metric,threshold:Number(threshold),cooldown_seconds:Number(cooldown)});}}>
        <h3 className="font-bold">Owner requirement</h3><label className="block text-xs font-semibold">Business requirement<textarea className={field} maxLength={300} required value={requirement} onChange={e=>setRequirement(e.target.value)} placeholder="Alert me when customers wait longer than two minutes"/></label>
        <div className="flex flex-wrap items-center gap-2"><button type="button" disabled={!requirement.trim() || propose.isPending} onClick={()=>propose.mutate()} className="rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-bold text-indigo-800 disabled:opacity-40">Propose condition from text</button>{proposalMsg && <span className="text-xs font-semibold text-emerald-700">{proposalMsg}</span>}</div>
        <label className="block text-xs font-semibold">Measurable condition<select className={field} value={metric} onChange={e=>{setMetric(e.target.value);setThreshold(metrics[e.target.value]?.min || 1);}}>{Object.entries(metrics).map(([key,m])=><option value={key} key={key}>{m.label}</option>)}</select></label>
        <label className="block text-xs font-semibold">Threshold ({metrics[metric]?.unit || "units"}, at or above)<input className={field} type="number" min={metrics[metric]?.min} max={metrics[metric]?.max} required value={threshold} onChange={e=>setThreshold(e.target.value)}/></label>
        <label className="block text-xs font-semibold">Alert cooldown (seconds)<input className={field} type="number" min={30} max={86400} required value={cooldown} onChange={e=>setCooldown(e.target.value)}/></label>
        <button disabled={!ready || !config || save.isPending} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-bold text-white disabled:opacity-40">Activate monitoring rule</button>{!ready && <p className="text-xs text-slate-500">Configure the required camera zones first.</p>}
      </form>
      <section className="glass-panel rounded-2xl p-5 space-y-3"><h3 className="font-bold">Active monitoring rules</h3>{!(config?.rules||[]).filter(r=>r.camera_id===Number(selected)).length && <p className="text-sm text-slate-500">No rules for this camera.</p>}{(config?.rules||[]).filter(r=>r.camera_id===Number(selected)).map(r=>{const t=tuningByRule[r.id];return <div key={r.id} className="rounded-xl border border-slate-200 p-3 space-y-1"><p className="text-sm font-bold">{r.requirement}</p><p className="text-xs text-slate-600">{metrics[r.metric]?.label} ≥ {r.threshold} · cooldown {r.cooldown_seconds}s</p>{t && <p className={`text-[11px] rounded-lg px-2 py-1 ${t.action==="relax"?"bg-amber-50 text-amber-800":"bg-slate-50 text-slate-600"}`}>Feedback: {t.feedback.useful} useful · {t.feedback.false_alarm} false alarm · {t.reason}{t.action==="relax"?` Suggested: ≥ ${t.suggested_threshold} ${t.unit}, cooldown ${t.suggested_cooldown_seconds}s.`:""}</p>}<button disabled={remove.isPending} className="mt-1 text-xs font-bold text-rose-700" onClick={()=>remove.mutate(r.id)}>Remove rule</button></div>;})}</section>
    </div>
    <section className="glass-panel rounded-2xl p-5 space-y-3"><h3 className="font-bold">Rule alerts · last 24 hours</h3>{!summary?.alerts?.length && <p className="text-sm text-slate-500">No observed rule violations.</p>}{summary?.alerts?.map(a=><div key={a.id} className="rounded-xl border border-amber-200 p-3"><p className="font-semibold text-sm">{a.meta_json.requirement}</p><p className="text-xs text-slate-600">Observed {a.meta_json.observed_value} / threshold {a.meta_json.threshold} · {new Date(a.occurred_at).toLocaleString()}</p></div>)}<Link to="/events" className="text-sm font-bold text-indigo-700">View event timeline →</Link></section>
  </div>;
}
