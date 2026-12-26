// Phase 11: compare branches. Every number is counted on the server from the event log, camera status and alert log
// for the chosen window; the totals row is counted separately and the page says whether the branches add up.
// A login limited to some branches sees only those.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { api } from "../api.js";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "../components/ui.jsx";

const RANGES = [[1, "Today"], [7, "Last 7 days"], [30, "Last 30 days"]];
const SEV = ["critical", "high", "medium", "low"];

function Row({ r, total = false }) {
  const Cell = "td";
  return (
    <tr className={total ? "border-t-2 border-line font-semibold" : "border-t border-line"} data-testid={total ? "branch-total" : "branch-row"}>
      {total ? <th scope="row" className="p-3 text-left">All branches</th>
        : <th scope="row" className="p-3 text-left font-medium">{r.name}</th>}
      <Cell className="p-3 tabular-nums">{r.online} of {r.cameras}</Cell>
      <Cell className="p-3 tabular-nums">{r.events}</Cell>
      <Cell className="p-3 tabular-nums">{r.needs_a_look}</Cell>
      <Cell className="p-3 tabular-nums">{r.alerts_sent}</Cell>
      <Cell className="p-3 tabular-nums">{r.events_per_camera ?? "–"}</Cell>
      {!total && (
        <Cell className="p-3 text-xs text-ink-soft">
          {SEV.filter((s) => r.by_severity[s]).map((s) => `${s} ${r.by_severity[s]}`).join(" · ") || "–"}
        </Cell>
      )}
      {total && <Cell className="p-3 text-xs text-ink-soft">–</Cell>}
    </tr>
  );
}

// On a phone the seven columns do not fit, so each branch is a card with every figure visible (no sideways scroll).
function BranchCard({ r, total = false }) {
  const sev = SEV.filter((s) => r.by_severity?.[s]).map((s) => `${s} ${r.by_severity[s]}`).join(" · ");
  const items = [["Cameras online", `${r.online} of ${r.cameras}`], ["Events", r.events], ["Serious, not looked at", r.needs_a_look],
    ["Alerts sent", r.alerts_sent], ["Events per camera", r.events_per_camera ?? "–"]];
  return (
    <li className={`card p-4 ${total ? "border-2" : ""}`} data-testid={total ? "branch-card-total" : "branch-card"}>
      <h3 className="font-semibold">{total ? "All branches" : r.name}</h3>
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {items.map(([k, v]) => (
          <div key={k}><dt className="text-xs text-ink-muted">{k}</dt><dd className="font-medium tabular-nums">{v}</dd></div>
        ))}
      </dl>
      {!total && sev && <p className="mt-2 text-xs text-ink-soft">{sev}</p>}
    </li>
  );
}

export default function BranchesPage() {
  const [days, setDays] = useState(1);
  const q = useQuery({ queryKey: ["branches", days], queryFn: () => api.branchSummary(days) });
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const limited = Array.isArray(me.data?.user?.site_ids);
  return (
    <div className="space-y-5">
      <PageHeader title="Branches"
        subtitle={limited ? "The branches your login covers." : "Each branch side by side: cameras, events and what still needs a look."} />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Time range">
        {RANGES.map(([d, label]) => (
          <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}
            className={`btn btn-sm ${days === d ? "btn-primary" : "btn-secondary"}`}>{label}</button>
        ))}
      </div>
      {q.isError ? <ErrorState onRetry={() => q.refetch()} message={q.error?.message} />
        : !q.data ? <div className="space-y-2" aria-busy="true"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div>
          : !q.data.branches.length ? (
            <EmptyState icon={Building2} title="No branches yet.">
              Add a branch in <Link className="text-brand underline" to="/sites">Cameras &amp; Sites</Link>.
            </EmptyState>
          ) : (
            <>
              <ul className="space-y-3 sm:hidden" aria-label="Branch comparison">
                {q.data.branches.map((r) => <BranchCard key={r.site_id} r={r} />)}
                {q.data.branches.length > 1 && <BranchCard r={q.data.totals} total />}
              </ul>
              <div className="card hidden overflow-x-auto sm:block" tabIndex={0} role="region" aria-label="Branch comparison">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="text-left text-xs text-ink-muted"><tr>
                    <th scope="col" className="p-3">Branch</th>
                    <th scope="col" className="p-3">Cameras online</th>
                    <th scope="col" className="p-3">Events</th>
                    <th scope="col" className="p-3">Serious, not looked at</th>
                    <th scope="col" className="p-3">Alerts sent</th>
                    <th scope="col" className="p-3">Events per camera</th>
                    <th scope="col" className="p-3">By severity</th>
                  </tr></thead>
                  <tbody>
                    {q.data.branches.map((r) => <Row key={r.site_id} r={r} />)}
                    {q.data.branches.length > 1 && <Row r={q.data.totals} total />}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-ink-muted" data-testid="branch-source">
                {q.data.source} {q.data.adds_up ? "The branches add up to the totals." : "The branches do not add up to the totals; please report this."}
                {" "}<Link className="text-brand underline" to="/events">See the events</Link>
              </p>
            </>
          )}
    </div>
  );
}
