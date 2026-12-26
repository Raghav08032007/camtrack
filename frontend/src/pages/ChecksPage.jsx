// Phase 9: bill (POS) and gate checks. Each item is a moment where the shop's own record and the camera disagree,
// listed for the owner to look at the footage. Nothing here says anyone did anything wrong.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ReceiptText } from "lucide-react";
import { api } from "../api.js";
import { EmptyState, ErrorState, PageHeader, Section, Skeleton } from "../components/ui.jsx";

const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
const money = (n) => (typeof n === "number" ? `₹${n.toLocaleString("en-IN")}` : "");
const TYPE = { sale: "Sale", void: "Cancelled bill", refund: "Refund", discount: "Discount", no_sale: "Drawer opened, no sale",
  gate_mismatch: "Gate register" };
const errText = (m) => m.error?.message || "Something went wrong. Please try again.";

async function readFile(input) {
  const file = input.files?.[0];
  return file ? file.text() : "";
}

// Several shops: the owner says which one the file is for (the server never guesses between shops).
function SitePicker({ id, value, onChange }) {
  const q = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const sites = q.data?.sites || [];
  if (sites.length < 2) return null;
  return (
    <label className="block text-sm font-medium sm:max-w-xs" htmlFor={id}>Which shop is this file for?
      <select id={id} className="input mt-1" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Let CamTrack choose (the shop with the right camera)</option>
        {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      </select>
    </label>
  );
}

function Precision({ rules }) {
  const rows = Object.entries(rules || {}).filter(([, r]) => r.listed > 0);
  if (!rows.length) return null;
  return (
    <div className="card overflow-x-auto p-4" tabIndex={0} role="region" aria-label="Precision by rule">
      <table className="w-full min-w-[520px] text-sm">
        <caption className="mb-2 text-left text-sm text-ink-muted">
          How often each rule found a real problem, from your own marks only.
        </caption>
        <thead><tr className="text-left text-ink-muted">
          <th scope="col" className="py-1 pr-3 font-medium">Rule</th>
          <th scope="col" className="py-1 pr-3 text-right font-medium">Listed</th>
          <th scope="col" className="py-1 pr-3 text-right font-medium">Real problem</th>
          <th scope="col" className="py-1 pr-3 text-right font-medium">Nothing wrong</th>
          <th scope="col" className="py-1 text-right font-medium">Precision</th>
        </tr></thead>
        <tbody>{rows.map(([key, r]) => (
          <tr key={key} className="border-t border-line">
            <th scope="row" className="py-2 pr-3 text-left font-normal">{r.label}</th>
            <td className="py-2 pr-3 text-right tabular-nums">{r.listed}</td>
            <td className="py-2 pr-3 text-right tabular-nums">{r.real_problem}</td>
            <td className="py-2 pr-3 text-right tabular-nums">{r.nothing_wrong}</td>
            <td className="py-2 text-right tabular-nums">
              {r.precision === null ? <span className="text-ink-muted">Not reviewed yet</span> : `${Math.round(r.precision * 100)}%`}
            </td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

function CheckCard({ item, rules }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const review = useMutation({
    mutationFn: (verdict) => api.reviewCheck(item.id, verdict, note),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["checks"] }),
  });
  const ev = item.evidence || {};
  const video = ev.video || {};
  const footage = item.matched_event_id ? `/events?event=${item.matched_event_id}`
    : video.window_start ? `/events?start=${encodeURIComponent(video.window_start)}&end=${encodeURIComponent(video.window_end)}` : null;
  const reviewed = item.review_status !== "pending_review";
  const noteId = `note-${item.id}`;
  return (
    <article className="card space-y-3 p-4" data-testid="check-item" aria-labelledby={`check-${item.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="badge badge-warn">{item.source === "gate" ? "Gate" : "Bill"}</span>
        <span className="text-sm text-ink-muted tabular-nums">{when(item.occurred_at)}</span>
        {reviewed && <span className="badge badge-neutral">
          {item.review_status === "confirmed" ? "Marked: real problem" : "Marked: nothing wrong"}</span>}
      </div>
      <h3 id={`check-${item.id}`} className="font-semibold">{rules[item.flag_rule] || TYPE[item.exception_type]}</h3>
      <p className="text-sm text-ink-soft">
        {item.source === "gate" ? (item.evidence?.gate?.vehicle_in_register ? `Register: ${item.evidence.gate.vehicle_in_register}` : item.external_ref)
          : <>{TYPE[item.exception_type] || item.exception_type} · bill {item.external_ref}{item.amount_rupees ? ` · ${money(item.amount_rupees)}` : ""}</>}
      </p>
      {ev.reasons?.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm">{ev.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
      {(video.cameras?.length > 0 || ev.gate?.cameras?.length > 0) && (
        <p className="text-xs text-ink-muted">Cameras checked: {(video.cameras || ev.gate.cameras).join(", ")}</p>)}
      <div className="flex flex-wrap items-end gap-2">
        {footage && <Link className="btn btn-secondary btn-sm" to={footage}>See the footage</Link>}
        {!reviewed && <>
          <label htmlFor={noteId} className="sr-only">Note (optional)</label>
          <input id={noteId} className="input min-w-0 flex-1 sm:max-w-xs" placeholder="Note (optional)" value={note}
            onChange={(e) => setNote(e.target.value)} maxLength={255} />
          <button type="button" className="btn btn-secondary btn-sm" disabled={review.isPending}
            onClick={() => review.mutate("real_problem")}>Real problem</button>
          <button type="button" className="btn btn-secondary btn-sm" disabled={review.isPending}
            onClick={() => review.mutate("nothing_wrong")}>Nothing wrong</button>
        </>}
        {reviewed && <button type="button" className="btn btn-ghost btn-sm" disabled={review.isPending}
          onClick={() => review.mutate("pending")}>Undo mark</button>}
      </div>
      {review.isError && <p role="alert" className="text-sm text-danger">{errText(review)}</p>}
    </article>
  );
}

function ClockHint({ cc, onApply }) {
  if (!cc?.enough_data) {
    return <p className="text-sm text-ink-muted">Clock check needs at least 20 ordinary sales and counter-camera data
      ({cc?.sales_considered ?? 0} sales in this file).</p>;
  }
  const mins = cc.best_offset_seconds / 60;
  const gain = Math.round((cc.share_at_best - cc.share_at_zero) * 100);
  if (cc.best_offset_seconds === 0 || gain < 10) {
    return <p className="text-sm text-ink-soft">The POS clock looks right: {Math.round(cc.share_at_zero * 100)}% of sales had a customer
      seen at the counter at the bill time.</p>;
  }
  return (
    <div role="status" className="rounded-control border border-warn/30 bg-warn-soft p-3 text-sm">
      <p>The POS clock looks {Math.abs(mins)} min {mins > 0 ? "fast" : "slow"}: with that correction
        {" "}{Math.round(cc.share_at_best * 100)}% of sales had a customer seen at the counter, against
        {" "}{Math.round(cc.share_at_zero * 100)}% without it.</p>
      <button type="button" className="btn btn-secondary btn-sm mt-2" onClick={() => onApply(cc.best_offset_seconds)}>
        Use this correction</button>
    </div>
  );
}

function PosImport() {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [offsetMin, setOffsetMin] = useState("0");
  const [discount, setDiscount] = useState("20");
  const [siteId, setSiteId] = useState("");
  const body = (dry) => ({ csv_text: text, dry_run: dry, ...(siteId ? { site_id: Number(siteId) } : {}), clock_offset_seconds: Math.round(Number(offsetMin || 0) * 60),
    discount_pct: Number(discount || 20) });
  const preview = useMutation({ mutationFn: () => api.importPosExport(body(true)) });
  const save = useMutation({ mutationFn: () => api.importPosExport(body(false)),
    onSuccess: () => { preview.reset(); qc.invalidateQueries({ queryKey: ["checks"] }); } });
  const res = save.data || preview.data;
  return (
    <form className="card space-y-3 p-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <p className="text-sm text-ink-soft">Export a day of bills from your billing software as CSV. It needs the bill time and
        the bill type (sale, cancelled, refund, discount, drawer opened). Cashier names are not read.</p>
      <label className="block text-sm font-medium">POS export file (CSV)
        <input type="file" accept=".csv,text/csv" className="input mt-1"
          onChange={async (e) => { setText(await readFile(e.target)); preview.reset(); save.reset(); }} />
      </label>
      <details><summary className="cursor-pointer text-sm">Or paste the CSV text</summary>
        <label className="sr-only" htmlFor="pos-text">CSV text</label>
        <textarea id="pos-text" className="input mt-2 h-28 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
      </details>
      <SitePicker id="pos-site" value={siteId} onChange={setSiteId} />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm font-medium">POS clock correction (minutes fast; negative if slow)
          <input type="number" step="0.5" className="input mt-1" value={offsetMin} onChange={(e) => setOffsetMin(e.target.value)} />
        </label>
        <label className="block text-sm font-medium">List discounts from (%)
          <input type="number" min="1" max="100" className="input mt-1" value={discount} onChange={(e) => setDiscount(e.target.value)} />
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-secondary" disabled={!text || preview.isPending} onClick={() => preview.mutate()}>
          {preview.isPending ? "Checking…" : "Check first (nothing saved)"}</button>
        <button type="submit" className="btn btn-primary" disabled={!text || save.isPending}>
          {save.isPending ? "Importing…" : "Import and check"}</button>
      </div>
      {(preview.isError || save.isError) && <p role="alert" className="text-sm text-danger">{errText(preview.isError ? preview : save)}</p>}
      {res && !res.error && (
        <div role="status" className="space-y-2 text-sm" data-testid="pos-import-result">
          <p className="font-medium">{res.dry_run ? "Check only, nothing saved: " : "Imported: "}
            {res.counts.bills} bills read, {res.counts.flagged} listed for a look, {res.counts.explained} matched the camera,
            {" "}{res.counts.no_video} could not be checked (no camera data){res.counts.duplicates ? `, ${res.counts.duplicates} already imported` : ""}.</p>
          {!res.counter_cameras.length && <p className="text-warn">No counter camera found: draw queue, service and counter zones on
            the counter camera first (<Link className="underline" to="/sites">Cameras &amp; sites</Link>).</p>}
          {res.error_count > 0 && <details><summary className="cursor-pointer">{res.error_count} lines could not be read</summary>
            <ul className="mt-1 list-disc pl-5">{res.errors.map((e) => <li key={e.line}>Line {e.line}: {e.error}</li>)}</ul></details>}
          <ClockHint cc={res.clock_check} onApply={(s) => { setOffsetMin(String(s / 60)); preview.reset(); }} />
        </div>
      )}
    </form>
  );
}

function GateImport() {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [tol, setTol] = useState("5");
  const [siteId, setSiteId] = useState("");
  const save = useMutation({ mutationFn: () => api.importGateRegister({ csv_text: text, tolerance_minutes: Number(tol || 5),
    ...(siteId ? { site_id: Number(siteId) } : {}) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["checks"] }) });
  const c = save.data?.check;
  return (
    <form className="card space-y-3 p-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <p className="text-sm text-ink-soft">The guard's vehicle register as CSV: date and time, and optionally vehicle number,
        in/out and purpose. CamTrack does not read number plates; it compares times with vehicles the gate camera saw.</p>
      <label className="block text-sm font-medium">Gate register file (CSV)
        <input type="file" accept=".csv,text/csv" className="input mt-1" onChange={async (e) => { setText(await readFile(e.target)); save.reset(); }} />
      </label>
      <SitePicker id="gate-site" value={siteId} onChange={setSiteId} />
      <label className="block text-sm font-medium sm:max-w-xs">Allowed time difference (minutes)
        <input type="number" min="1" max="60" className="input mt-1" value={tol} onChange={(e) => setTol(e.target.value)} />
      </label>
      <button type="submit" className="btn btn-primary" disabled={!text || save.isPending}>
        {save.isPending ? "Importing…" : "Import and compare"}</button>
      {save.isError && <p role="alert" className="text-sm text-danger">{errText(save)}</p>}
      {save.data && <div role="status" className="text-sm" data-testid="gate-import-result">
        <p>{save.data.added} register lines added. {c ? <>Camera saw {c.camera_visits} vehicles; {c.matched} matched the register{c.matched_by_plate ? ` (${c.matched_by_plate} by number plate)` : ""},
          {" "}{c.flagged} listed for a look, {c.not_checked} could not be checked (camera not confirmed online).</> : null}</p>
        {c && !c.gate_cameras.length && <p className="text-warn">No gate camera found: draw a gate zone on the gate camera first.</p>}
        {save.data.error_count > 0 && <p>{save.data.error_count} lines could not be read.</p>}
      </div>}
    </form>
  );
}

export default function ChecksPage() {
  const [show, setShow] = useState("needs_look");
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const allowed = ["owner", "manager"].includes(me.data?.user?.role);
  const q = useQuery({ queryKey: ["checks", show], queryFn: () => api.checks(show), enabled: allowed });
  return (
    <div className="space-y-6">
      <PageHeader title="Bill & gate checks"
        subtitle="Moments where your bills or gate register and the camera disagree. Listed for you to look at the footage, not an accusation." />
      {me.isSuccess && !allowed ? <p className="card p-4 text-sm">Only the owner or a manager can see bill and gate checks.</p> : <>
        <Section id="needs" title={show === "needs_look" ? "Needs a look" : "All listed checks"}
          action={<label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={show === "listed"} onChange={(e) => setShow(e.target.checked ? "listed" : "needs_look")} />
            Show reviewed too</label>}>
          {q.isLoading || me.isLoading ? <div className="space-y-2"><Skeleton className="h-24 w-full" /><Skeleton className="h-24 w-full" /></div>
            : q.isError ? <ErrorState onRetry={() => q.refetch()} message={errText(q)} />
            : q.data.items.length ? <div className="grid gap-3 xl:grid-cols-2">{q.data.items.map((i) => <CheckCard key={i.id} item={i} rules={q.data.rules} />)}</div>
            : <EmptyState icon={ReceiptText} title={q.data.listed ? "Nothing waiting: every listed check is marked." : "No checks yet."}>
                {q.data.listed ? null : "Import a POS export or a gate register below."}</EmptyState>}
          {q.data && <Precision rules={q.data.precision_by_rule} />}
        </Section>
        <Section id="pos" title="Import bills (POS export)"><PosImport /></Section>
        <Section id="gate" title="Import the gate register"><GateImport /></Section>
        <p className="text-sm text-ink-muted">Staff check-in and consent are on <Link className="text-brand underline" to="/staff">Staff &amp; consent</Link>.</p>
      </>}
    </div>
  );
}
