// Phase 10: vehicles at the gate. Counts, times and waiting time come from the vehicle detector and gate zone.
// Number plates are personal data: plate reading is off unless the owner turns it on, and no plate reader is
// installed yet, so plates show as "not read". The owner's lists (known / watch) are matched only when a plate is read.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Truck } from "lucide-react";
import { api } from "../api.js";
import { EmptyState, ErrorState, PageHeader, Section, Skeleton } from "../components/ui.jsx";

const RANGES = [["day", "Last 24 hours", 1], ["week", "Last 7 days", 7], ["month", "Last 30 days", 30]];
const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const errText = (m) => m.error?.message || "Something went wrong. Please try again.";
const KIND = { car: "Car", truck: "Truck or lorry", motorcycle: "Two-wheeler", bus: "Bus", unknown: "Vehicle" };

function PlateReading({ data, isOwner }) {
  const qc = useQueryClient();
  const set = useMutation({
    mutationFn: (on) => api.setPlateReading(on),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["vehicles"] }),
  });
  return (
    <div className="card space-y-3 p-4" data-testid="plate-reading">
      <p className="text-sm"><span className="font-semibold">Plate reading is {data.plate_reading_enabled ? "on" : "off"}.</span>{" "}
        {data.reader_note}</p>
      <p className="text-sm text-ink-soft">Number plates are personal data. While plate reading is off, CamTrack deletes any plate
        text before it is saved. Turn it on only if you need it, and tell visitors with a sign at the gate.</p>
      {isOwner ? (
        <button type="button" className="btn btn-secondary btn-sm" disabled={set.isPending}
          onClick={() => set.mutate(!data.plate_reading_enabled)}>
          {data.plate_reading_enabled ? "Turn plate reading off" : "Turn plate reading on"}</button>
      ) : <p className="text-xs text-ink-muted">Only the owner can turn plate reading on or off.</p>}
      {set.isError && <p role="alert" className="text-sm text-danger">{errText(set)}</p>}
    </div>
  );
}

function Visits({ data }) {
  if (!data.visits.length) {
    return <EmptyState icon={Truck} title="No vehicles seen at a gate in this time.">
      Vehicles are counted when a camera has a gate area drawn. <Link className="text-brand underline" to="/sites">Draw a gate area</Link>.
    </EmptyState>;
  }
  return (
    <div className="space-y-3">
      <ul className="flex flex-wrap gap-2 text-sm" aria-label="Vehicles by type">
        {Object.entries(data.by_kind).map(([k, n]) => (
          <li key={k} className="rounded-control border border-line bg-surface px-3 py-1.5">
            {KIND[k] || k}: <b className="tabular-nums">{n}</b></li>
        ))}
        <li className="rounded-control border border-line bg-surface px-3 py-1.5">Plates read: <b className="tabular-nums">{data.plates_read}</b>
          {" "}of <span className="tabular-nums">{data.total}</span></li>
      </ul>
      <div className="card overflow-x-auto" tabIndex={0} role="region" aria-label="Vehicle visits">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-ink-muted"><tr>
            <th scope="col" className="p-3">When</th><th scope="col" className="p-3">Camera</th>
            <th scope="col" className="p-3">Vehicle</th><th scope="col" className="p-3">Plate</th>
            <th scope="col" className="p-3">At the gate</th><th scope="col" className="p-3"><span className="sr-only">Footage</span></th>
          </tr></thead>
          <tbody className="divide-y divide-line">
            {data.visits.map((v) => (
              <tr key={v.event_id} data-testid="vehicle-visit">
                <td className="p-3 whitespace-nowrap">{when(v.first_seen)}</td>
                <td className="p-3">{v.camera}</td>
                <td className="p-3">{KIND[v.kind] || "Vehicle"}{v.sightings > 1 && <span className="text-ink-muted"> · seen {v.sightings}×</span>}</td>
                <td className="p-3">{v.plate ? <>
                  <span className="font-mono">{v.plate_display || v.plate}</span>
                  {v.list && <span className={`badge ml-2 ${v.list.list_type === "watch" ? "badge-warn" : "badge-neutral"}`}>
                    {v.list.list_type === "watch" ? "Watch list" : "Known"}{v.list.label ? `: ${v.list.label}` : ""}</span>}
                </> : <span className="text-ink-muted">not read</span>}</td>
                <td className="p-3 tabular-nums">{v.dwell_seconds ? `${Math.round(v.dwell_seconds / 60)} min or more` : "—"}</td>
                <td className="p-3"><Link className="text-brand underline" to={`/events?event=${v.event_id}`}>See the footage</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Lists() {
  const qc = useQueryClient();
  const lists = useQuery({ queryKey: ["vehicleLists"], queryFn: api.vehicleLists });
  const [plate, setPlate] = useState("");
  const [type, setType] = useState("known");
  const [label, setLabel] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["vehicleLists"] });
  const add = useMutation({
    mutationFn: () => api.addVehicleListEntry({ plate, list_type: type, label }),
    onSuccess: () => { setPlate(""); setLabel(""); refresh(); },
  });
  const remove = useMutation({ mutationFn: (id) => api.removeVehicleListEntry(id), onSuccess: refresh });
  return (
    <div className="space-y-3">
      <form className="card grid gap-3 p-4 sm:grid-cols-4 sm:items-end" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <div>
          <label htmlFor="vl-plate" className="block text-sm font-medium">Plate number</label>
          <input id="vl-plate" className="input mt-1 font-mono uppercase" value={plate} onChange={(e) => setPlate(e.target.value)}
            placeholder="TN 09 AB 1234" required maxLength={16} autoComplete="off" spellCheck={false} />
        </div>
        <div>
          <label htmlFor="vl-type" className="block text-sm font-medium">List</label>
          <select id="vl-type" className="input mt-1" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="known">Known (staff, suppliers)</option>
            <option value="watch">Watch (tell me when it comes)</option>
          </select>
        </div>
        <div>
          <label htmlFor="vl-label" className="block text-sm font-medium">Name or note</label>
          <input id="vl-label" className="input mt-1" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={80} placeholder="Milk supplier" />
        </div>
        <button type="submit" className="btn btn-primary" disabled={add.isPending || !plate.trim()}>
          {add.isPending ? "Adding…" : "Add to list"}</button>
        {add.isError && <p role="alert" className="text-sm text-danger sm:col-span-4">{errText(add)}</p>}
      </form>
      {type === "watch" && <p className="text-sm text-ink-soft">A watch-list plate creates a "Watch-list vehicle at the gate" alert.
        Who hears about it is decided by your <Link className="text-brand underline" to="/rules">alert rules</Link>. Plate reads can be wrong: check the photo first.</p>}
      {lists.isLoading ? <Skeleton className="h-12 w-full" /> : lists.isError ? <ErrorState onRetry={() => lists.refetch()} message={errText(lists)} />
        : lists.data.entries.length ? (
          <ul className="card divide-y divide-line">
            {lists.data.entries.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm" data-testid="vehicle-list-entry">
                <span><span className="font-mono">{e.display}</span>{" "}
                  <span className={`badge ${e.list_type === "watch" ? "badge-warn" : "badge-neutral"}`}>{e.list_type === "watch" ? "Watch" : "Known"}</span>
                  {e.label && <span className="text-ink-soft"> · {e.label}</span>}</span>
                <button type="button" className="btn btn-ghost btn-sm" disabled={remove.isPending}
                  aria-label={`Remove ${e.display} from the list`} onClick={() => remove.mutate(e.id)}>Remove</button>
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-ink-muted">No plates on your lists yet.</p>}
    </div>
  );
}

export default function VehiclesPage() {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const role = me.data?.user?.role;
  const allowed = ["owner", "manager"].includes(role);
  const [range, setRange] = useState("day");
  const days = RANGES.find((r) => r[0] === range)[2];
  const q = useQuery({
    queryKey: ["vehicles", range],
    queryFn: () => api.vehicles({ start: new Date(Date.now() - days * 864e5).toISOString(), end: new Date().toISOString() }),
    enabled: allowed,
    refetchInterval: 30000,
  });
  return (
    <div className="space-y-6">
      <PageHeader title="Vehicles" subtitle="Vehicles seen at your gate cameras: when, what kind, and how long they stayed." />
      {me.isSuccess && !allowed ? <p className="card p-4 text-sm">Only the owner or a manager can see vehicles and number plates.</p> : <>
        {q.data && <PlateReading data={q.data} isOwner={role === "owner"} />}
        <Section id="visits" title="Visits"
          action={<div role="group" aria-label="Time range" className="inline-flex rounded-control border border-line bg-surface p-1 text-xs font-bold">
            {RANGES.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={range === k} onClick={() => setRange(k)}
                className={`min-h-touch rounded-lg px-3 ${range === k ? "bg-slate-900 text-white" : "text-ink-soft"}`}>{label}</button>
            ))}
          </div>}>
          {q.isError ? <ErrorState onRetry={() => q.refetch()} message={errText(q)} />
            : q.data ? <Visits data={q.data} /> : <Skeleton className="h-24 w-full" />}
        </Section>
        {allowed && <Section id="lists" title="Your vehicle lists"
          help="Plates are matched against these lists only when a plate is read. Look-alike characters (0 and O, 8 and B) are allowed for.">
          <Lists />
        </Section>}
      </>}
    </div>
  );
}
