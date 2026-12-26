// Phase 9: staff roster with recorded consent. Check-in only for people who agreed; withdrawing deletes their records.
// No face recognition and no work scores: the counter camera counts people in the counter area, not who they are.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { api } from "../api.js";
import { EmptyState, ErrorState, PageHeader, Section, Skeleton } from "../components/ui.jsx";

const LANGS = [["en", "English"], ["ta", "தமிழ்"], ["hi", "हिन्दी"]];
const day = (iso) => (iso ? new Date(iso).toLocaleDateString([], { dateStyle: "medium" }) : "");
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { timeStyle: "short" }) : "");
const errText = (m) => m.error?.message || "Something went wrong. Please try again.";

function useNotice(lang) {
  return useQuery({ queryKey: ["consentNotice", lang], queryFn: () => api.staffConsentNotice(lang) });
}

function ConsentFields({ idPrefix, method, setMethod, lang, setLang, methods }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="block text-sm font-medium" htmlFor={`${idPrefix}-method`}>How did they agree?
        <select id={`${idPrefix}-method`} className="input mt-1" value={method} onChange={(e) => setMethod(e.target.value)} required>
          <option value="">Choose one</option>
          {Object.entries(methods || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <label className="block text-sm font-medium" htmlFor={`${idPrefix}-lang`}>Notice language they read
        <select id={`${idPrefix}-lang`} className="input mt-1" value={lang} onChange={(e) => setLang(e.target.value)}>
          {LANGS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
    </div>
  );
}

function Notice() {
  const [lang, setLang] = useState("en");
  const n = useNotice(lang);
  return (
    <div className="card space-y-3 p-4">
      <label className="block text-sm font-medium sm:max-w-xs">Show the notice in
        <select className="input mt-1" value={lang} onChange={(e) => setLang(e.target.value)}>
          {LANGS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      {n.isLoading ? <Skeleton className="h-20 w-full" /> : n.isError ? <ErrorState onRetry={() => n.refetch()} /> : <>
        <blockquote lang={n.data.language} className="rounded-control border border-line bg-canvas p-3 text-sm leading-relaxed"
          data-testid="consent-notice">{n.data.text}</blockquote>
        {n.data.needs_native_review && <p className="text-xs text-ink-muted">This translation still needs a native speaker's review.</p>}
        <p className="text-xs text-ink-muted">Show or print this for each person before they agree. Notice version {n.data.version}.</p>
      </>}
    </div>
  );
}

function AddStaff({ methods }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [badge, setBadge] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [method, setMethod] = useState("");
  const [lang, setLang] = useState("en");
  const add = useMutation({
    mutationFn: () => api.addStaffMember({ name, badge_code: badge, consent_granted: agreed,
      ...(agreed ? { consent_method: method, consent_language: lang } : {}) }),
    onSuccess: () => { setName(""); setBadge(""); setAgreed(false); setMethod(""); qc.invalidateQueries({ queryKey: ["staffRoster"] }); },
  });
  return (
    <form className="card space-y-3 p-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm font-medium">Name
          <input className="input mt-1" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="off" />
        </label>
        <label className="block text-sm font-medium">Badge or QR code
          <input className="input mt-1" value={badge} onChange={(e) => setBadge(e.target.value)} required maxLength={64} autoComplete="off" />
        </label>
      </div>
      <label className="flex min-h-touch items-center gap-2 text-sm">
        <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
        They read the notice and agreed to badge check-in
      </label>
      {agreed && <ConsentFields idPrefix="add" method={method} setMethod={setMethod} lang={lang} setLang={setLang} methods={methods} />}
      <button type="submit" className="btn btn-primary" disabled={add.isPending || !name || !badge || (agreed && !method)}>
        {add.isPending ? "Adding…" : "Add to roster"}</button>
      {add.isError && <p role="alert" className="text-sm text-danger">{errText(add)}</p>}
    </form>
  );
}

function Member({ m, methods, openShift }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState(null); // "give" | "withdraw"
  const [method, setMethod] = useState("");
  const [lang, setLang] = useState("en");
  const refresh = () => { qc.invalidateQueries({ queryKey: ["staffRoster"] }); qc.invalidateQueries({ queryKey: ["staffShifts"] }); };
  const consent = useMutation({
    mutationFn: (granted) => api.setStaffConsent(m.id, granted ? { granted, consent_method: method, consent_language: lang } : { granted }),
    onSuccess: () => { setMode(null); refresh(); },
  });
  const checkIn = useMutation({ mutationFn: () => api.staffCheckIn({ staff_id: m.id, method: "badge" }), onSuccess: refresh });
  const checkOut = useMutation({ mutationFn: () => api.staffCheckOut(openShift.checkin_id), onSuccess: refresh });
  const status = m.consent_granted ? `Agreed ${day(m.consent_recorded_at)} (${methods?.[m.consent_method] || m.consent_method || "method not recorded"})`
    : m.consent_withdrawn_at ? `Withdrew consent ${day(m.consent_withdrawn_at)}` : "Has not agreed";
  const err = [consent, checkIn, checkOut].find((x) => x.isError);
  return (
    <li className="card space-y-3 p-4" data-testid="staff-member">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-semibold">{m.name} <span className="font-normal text-ink-muted">· {m.badge_code}</span></p>
          <p className="text-sm text-ink-soft">{status}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {m.consent_granted && !openShift && <button type="button" className="btn btn-secondary btn-sm" disabled={checkIn.isPending}
            onClick={() => checkIn.mutate()}>Check in</button>}
          {m.consent_granted && openShift && <button type="button" className="btn btn-secondary btn-sm" disabled={checkOut.isPending}
            onClick={() => checkOut.mutate()}>Check out</button>}
          {!m.consent_granted && mode !== "give" && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setMode("give")}>Record consent</button>}
          {m.consent_granted && mode !== "withdraw" && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode("withdraw")}>Withdraw consent</button>}
        </div>
      </div>
      {mode === "give" && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); consent.mutate(true); }}>
        <ConsentFields idPrefix={`give-${m.id}`} method={method} setMethod={setMethod} lang={lang} setLang={setLang} methods={methods} />
        <div className="flex gap-2">
          <button type="submit" className="btn btn-primary btn-sm" disabled={!method || consent.isPending}>Save consent</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(null)}>Cancel</button>
        </div>
      </form>}
      {mode === "withdraw" && <div role="group" aria-label={`Withdraw consent for ${m.name}`} className="space-y-2 rounded-control border border-danger/30 bg-danger-soft p-3 text-sm">
        <p>Withdrawing stops check-in for {m.name} and deletes all of their check-in records. This cannot be undone.</p>
        <div className="flex gap-2">
          <button type="button" className="btn btn-danger btn-sm" disabled={consent.isPending} onClick={() => consent.mutate(false)}>Withdraw and delete records</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMode(null)}>Cancel</button>
        </div>
      </div>}
      {consent.isSuccess && consent.data?.deleted_checkins > 0 && <p role="status" className="text-sm">{consent.data.deleted_checkins} check-in records deleted.</p>}
      {err && <p role="alert" className="text-sm text-danger">{errText(err)}</p>}
    </li>
  );
}

export default function StaffPage() {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const allowed = ["owner", "manager"].includes(me.data?.user?.role);
  const roster = useQuery({ queryKey: ["staffRoster"], queryFn: api.listStaffRoster, enabled: allowed });
  const shifts = useQuery({ queryKey: ["staffShifts"], queryFn: () => api.staffShiftSummary(24), enabled: allowed });
  const notice = useNotice("en");
  const methods = notice.data?.methods;
  const open = Object.fromEntries((shifts.data?.summaries || []).filter((s) => !s.checked_out_at).map((s) => [s.staff_id, s]));
  return (
    <div className="space-y-6">
      <PageHeader title="Staff & consent"
        subtitle="Badge or QR check-in, only for staff who agreed. No face recognition and no work scores." />
      {me.isSuccess && !allowed ? <p className="card p-4 text-sm">Only the owner or a manager can manage staff.</p> : <>
        <Section id="notice" title="The notice staff read first"><Notice /></Section>
        <Section id="add" title="Add a staff member"><AddStaff methods={methods} /></Section>
        <Section id="roster" title="Roster">
          {roster.isLoading ? <Skeleton className="h-20 w-full" /> : roster.isError ? <ErrorState onRetry={() => roster.refetch()} message={errText(roster)} />
            : roster.data.roster.length ? <ul className="space-y-3">{roster.data.roster.map((m) => <Member key={m.id} m={m} methods={methods} openShift={open[m.id]} />)}</ul>
            : <EmptyState icon={Users} title="No staff on the roster yet." />}
        </Section>
        <Section id="shifts" title="Shifts in the last 24 hours"
          help="Counter cover is how long the counter camera saw someone in the counter area during the shift. It is shown only when one person was checked in on that camera.">
          {shifts.isLoading ? <Skeleton className="h-16 w-full" /> : shifts.isError ? <ErrorState onRetry={() => shifts.refetch()} />
            : shifts.data.summaries.length ? <ul className="card divide-y divide-line">{shifts.data.summaries.map((s) => (
              <li key={s.checkin_id} className="flex flex-wrap justify-between gap-2 p-3 text-sm">
                <span><span className="font-medium">{s.staff_name}</span> · {time(s.checked_in_at)}–{s.checked_out_at ? time(s.checked_out_at) : "now"}
                  {" "}<span className="tabular-nums">({s.shift_minutes} min)</span></span>
                <span className="text-ink-soft">{s.time_at_post_minutes !== null ? <span className="tabular-nums">Counter covered {s.time_at_post_minutes} min</span> : s.note}</span>
              </li>))}</ul>
            : <p className="text-sm text-ink-muted">No shifts in the last 24 hours.</p>}
        </Section>
      </>}
    </div>
  );
}
