// Team: the owner invites managers and installers and chooses which branches each one may see (Phase 11).
// A limited login sees only its branches' cameras, events, clips and live view; the server enforces it.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import { Section } from "./ui.jsx";

function BranchPicker({ sites, value, onChange, idPrefix }) {
  const all = value === null;
  return (
    <fieldset className="space-y-1">
      <legend className="field-label">Branches</legend>
      <label className="flex min-h-touch items-center gap-2 text-sm">
        <input type="checkbox" id={`${idPrefix}-all`} checked={all} onChange={(e) => onChange(e.target.checked ? null : [])} />
        Every branch, including new ones
      </label>
      {!all && sites.map((s) => (
        <label key={s.id} className="flex min-h-touch items-center gap-2 pl-6 text-sm">
          <input type="checkbox" checked={value.includes(s.id)}
            onChange={(e) => onChange(e.target.checked ? [...value, s.id] : value.filter((x) => x !== s.id))} />
          {s.name}
        </label>
      ))}
    </fieldset>
  );
}

function Person({ u, sites, isOwner }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(u.site_ids);
  const save = useMutation({
    mutationFn: () => api.setUserBranches(u.id, value),
    onSuccess: () => { setEditing(false); qc.invalidateQueries({ queryKey: ["orgUsers"] }); },
  });
  const names = u.site_ids === null ? "every branch"
    : sites.filter((s) => u.site_ids.includes(s.id)).map((s) => s.name).join(", ") || "no branch";
  return (
    <li className="space-y-2 border-t border-line py-3 first:border-t-0" data-testid="team-person">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm"><span className="font-semibold">{u.name}</span> <span className="text-ink-muted">({u.email})</span>
          {" · "}{u.role}{u.role !== "owner" && <> · sees {names}</>}</p>
        {isOwner && u.role !== "owner" && !editing && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setValue(u.site_ids); setEditing(true); }}>
            Change branches</button>
        )}
      </div>
      {editing && (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <BranchPicker sites={sites} value={value} onChange={setValue} idPrefix={`p${u.id}`} />
          <div className="flex gap-2">
            <button type="submit" className="btn btn-primary btn-sm" disabled={save.isPending || (Array.isArray(value) && !value.length)}>Save</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
          </div>
          {save.isError && <p role="alert" className="text-sm text-danger">{save.error.message}</p>}
        </form>
      )}
    </li>
  );
}

export default function TeamSettings() {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const users = useQuery({ queryKey: ["orgUsers"], queryFn: api.listUsers, retry: false });
  const sitesQ = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const sites = sitesQ.data?.sites || [];
  const isOwner = me.data?.user?.role === "owner";
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "manager" });
  const [branches, setBranches] = useState(null);
  const [msg, setMsg] = useState("");
  const invite = useMutation({
    mutationFn: () => api.inviteUser({ ...form, site_ids: branches }),
    onSuccess: () => {
      setForm({ name: "", email: "", password: "", role: "manager" });
      setBranches(null);
      setMsg("Invited. Give them their email and password in person.");
      qc.invalidateQueries({ queryKey: ["orgUsers"] });
    },
  });
  if (users.isError) return null; // installers cannot list the team
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <Section title="Team and branches" help="Managers and installers can be limited to some branches.">
      <div className="card space-y-4 p-4">
        <ul aria-label="People in this account">
          {(users.data?.users || []).map((u) => <Person key={`${u.id}-${JSON.stringify(u.site_ids)}`} u={u} sites={sites} isOwner={isOwner} />)}
        </ul>
        {isOwner && (
          <form className="space-y-3 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); setMsg(""); invite.mutate(); }}>
            <h3 className="font-semibold">Invite someone</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="field-label" htmlFor="inv-name">Full name
                <input id="inv-name" className="input mt-1" autoComplete="off" value={form.name} onChange={set("name")} required /></label>
              <label className="field-label" htmlFor="inv-email">Email
                <input id="inv-email" type="email" className="input mt-1" autoComplete="off" spellCheck={false} value={form.email} onChange={set("email")} required /></label>
              <label className="field-label" htmlFor="inv-pass">Password (at least 6 characters)
                <input id="inv-pass" type="password" className="input mt-1" autoComplete="new-password" value={form.password} onChange={set("password")} required minLength={6} /></label>
              <label className="field-label" htmlFor="inv-role">Role
                <select id="inv-role" className="input mt-1" value={form.role} onChange={set("role")}>
                  <option value="manager">Manager</option><option value="installer">Installer</option>
                </select></label>
            </div>
            {sites.length > 1 && <BranchPicker sites={sites} value={branches} onChange={setBranches} idPrefix="inv" />}
            <button type="submit" className="btn btn-primary" disabled={invite.isPending || (Array.isArray(branches) && !branches.length)}>
              Invite</button>
            {invite.isError && <p role="alert" className="text-sm text-danger">{invite.error.message}</p>}
            {msg && <p role="status" className="text-sm text-ok">{msg}</p>}
          </form>
        )}
      </div>
    </Section>
  );
}
