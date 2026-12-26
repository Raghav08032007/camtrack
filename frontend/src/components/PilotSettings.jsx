// Phase 13: the pilot programme in Settings. The owner starts a pilot (with consent to what it records), everyone
// sees the measured scorecard, managers and the owner answer the weekly questions, and the owner downloads the
// shop's anonymised pilot report. Every number shown comes from /api/pilot/scorecard; nothing is estimated here.
import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import { Section } from "./ui.jsx";

const pct = (x) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(1)}%`);
const num = (x, unit = "") => (x === null || x === undefined ? "–" : `${x}${unit}`);
const day = (iso) => (iso ? new Date(iso).toLocaleDateString([], { dateStyle: "medium" }) : "–");

function Msg({ children, tone = "ok" }) {
  if (!children) return null;
  const cls = tone === "bad" ? "bg-danger-soft text-danger" : "bg-ok-soft text-ok";
  return <p role={tone === "bad" ? "alert" : "status"} className={`rounded-control px-3 py-2 text-sm font-medium ${cls}`}>{children}</p>;
}

function StartPilot({ status, isOwner }) {
  const qc = useQueryClient();
  const [days, setDays] = useState(String(status.min_days));
  const [agree, setAgree] = useState(false);
  const [msg, setMsg] = useState(null);
  const start = useMutation({
    mutationFn: () => api.pilotEnroll(Number(days)),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["pilot"] }); qc.invalidateQueries({ queryKey: ["pilotScorecard"] }); },
    onError: (e) => setMsg(e.message),
  });
  if (!isOwner) return <p className="text-sm text-ink-soft">Only the owner can start a pilot.</p>;
  return (
    <form className="space-y-3" data-testid="pilot-start" onSubmit={(e) => { e.preventDefault(); setMsg(null); start.mutate(); }}>
      <h3 className="font-semibold">Start a pilot</h3>
      <p className="rounded-control bg-canvas p-3 text-sm text-ink-soft" data-testid="pilot-consent-text">{status.consent_text}</p>
      <div className="max-w-xs">
        <label className="field-label" htmlFor="pilot-days">How many days ({status.min_days} to {status.max_days})</label>
        <input id="pilot-days" type="number" inputMode="numeric" className="input tabular-nums" min={status.min_days}
          max={status.max_days} step={1} value={days} onChange={(e) => setDays(e.target.value)} required />
      </div>
      <label className="flex min-h-touch cursor-pointer items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 shrink-0" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        <span>I agree to what the pilot records, as described above.</span>
      </label>
      <Msg tone="bad">{msg}</Msg>
      <button type="submit" className="btn btn-primary btn-sm" disabled={!agree || start.isPending}>
        {start.isPending ? "Starting…" : "Start the pilot"}</button>
    </form>
  );
}

function Scorecard({ card }) {
  const feats = Object.entries(card.features || {});
  const unrated = feats.reduce((n, [, f]) => n + f.unrated, 0);
  const worst = (f) => {
    const vals = (f.cameras || []).map((c) => c.false_alerts_per_day).filter((v) => typeof v === "number");
    return vals.length ? Math.max(...vals) : null;
  };
  const p = card.pilot;
  const tg = Object.entries(card.delivery || {});
  return (
    <div className="space-y-4" data-testid="pilot-scorecard">
      <p className="text-sm" data-testid="pilot-progress">
        <span className="font-semibold">Pilot {p.shop_code}</span>{" · "}
        {p.active ? `day ${Math.floor(p.window_days) + 1} of ${p.planned_days}` : `ended ${day(p.ended_at)} after ${p.window_days} days`}
        {" · started "}{day(p.started_at)}
      </p>
      <div className="overflow-x-auto rounded-control focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand" tabIndex={0}
        role="region" aria-label="Alerts during the pilot, by feature (scrolls sideways)">
        <table className="w-full min-w-[34rem] text-left text-sm">
          <caption className="sr-only">Alerts during the pilot, by feature</caption>
          <thead className="text-ink-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">Feature</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Alerts</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Rated</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Correct</th>
              <th scope="col" className="py-1 text-right font-medium">Worst camera false alerts / day</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line tabular-nums">
            {feats.length === 0 ? (
              <tr><td colSpan={5} className="py-3 text-ink-muted">No alerts yet during this pilot.</td></tr>
            ) : feats.map(([id, f]) => (
              <tr key={id} data-testid={`pilot-feature-${id}`}>
                <th scope="row" className="py-2 pr-3 font-medium">{f.name}</th>
                <td className="py-2 pr-3 text-right">{f.alerts}</td>
                <td className="py-2 pr-3 text-right">{f.rated_correct + f.rated_wrong}</td>
                <td className="py-2 pr-3 text-right">{pct(f.precision)}</td>
                <td className="py-2 text-right">{num(worst(f))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-sm text-ink-soft">
        {unrated > 0 ? `${unrated} alert(s) not rated yet. ` : ""}
        Only alerts you mark correct or false alarm on Alerts &amp; Clips count. False alerts per day are shown once a
        camera has been online for 24 hours. A feature can be promoted only after
        at least 3 pilot shops, 14 days each, with at least 9 in 10 alerts rated.
      </p>
      <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div><dt className="text-ink-muted">First camera added → online</dt>
          <dd className="font-semibold tabular-nums">{num(card.setup.first_camera_added_to_online_min, " min")}</dd></div>
        <div><dt className="text-ink-muted">Cameras online</dt>
          <dd className="font-semibold tabular-nums">{pct(card.uptime.online_share)}</dd></div>
        <div><dt className="text-ink-muted">Days CamTrack was used</dt>
          <dd className="font-semibold tabular-nums">{card.usage.days_with_any_use} by {card.usage.active_logins} login(s)</dd></div>
        <div><dt className="text-ink-muted">Alert delivery (median)</dt>
          <dd className="font-semibold tabular-nums">{tg.length ? tg.map(([ch, v]) => `${ch} ${num(v.latency_s_p50, " s")}`).join(", ") : "–"}</dd></div>
      </dl>
    </div>
  );
}

function Checkin() {
  const qc = useQueryClient();
  const [useful, setUseful] = useState("");
  const [pay, setPay] = useState("");
  const [price, setPrice] = useState("");
  const [comment, setComment] = useState("");
  const [msg, setMsg] = useState(null);
  const send = useMutation({
    mutationFn: () => api.pilotCheckin({ usefulness: Number(useful), would_pay: pay,
      monthly_price_inr: price === "" ? null : Number(price), comment }),
    onSuccess: () => {
      setMsg({ tone: "ok", text: "Thank you. This week's answers are saved." });
      setUseful(""); setPay(""); setPrice(""); setComment("");
      qc.invalidateQueries({ queryKey: ["pilotScorecard"] });
    },
    onError: (e) => setMsg({ tone: "bad", text: e.message }),
  });
  return (
    <form className="space-y-3" data-testid="pilot-checkin" onSubmit={(e) => { e.preventDefault(); setMsg(null); send.mutate(); }}>
      <h3 className="font-semibold">This week's questions</h3>
      <fieldset className="space-y-1">
        <legend className="field-label">How useful was CamTrack this week? (1 = not useful, 5 = very useful)</legend>
        <div className="flex flex-wrap gap-2">
          {[1, 2, 3, 4, 5].map((n) => (
            <label key={n} className="flex min-h-[44px] min-w-[44px] cursor-pointer items-center justify-center gap-1 rounded-control border border-line px-3 text-sm">
              <input type="radio" name="pilot-useful" value={n} checked={useful === String(n)} onChange={(e) => setUseful(e.target.value)} required />
              {n}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="space-y-1">
        <legend className="field-label">Would you pay for it?</legend>
        <div className="flex flex-wrap gap-2">
          {[["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"]].map(([v, l]) => (
            <label key={v} className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-control border border-line px-3 text-sm">
              <input type="radio" name="pilot-pay" value={v} checked={pay === v} onChange={(e) => setPay(e.target.value)} required />
              {l}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className="field-label" htmlFor="pilot-price">What would you pay per month, in ₹? (optional)</label>
          <input id="pilot-price" type="number" inputMode="numeric" min={0} step={1} className="input tabular-nums" value={price}
            onChange={(e) => setPrice(e.target.value)} /></div>
        <div><label className="field-label" htmlFor="pilot-comment">Anything else? (optional)</label>
          <textarea id="pilot-comment" className="input" rows={2} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} /></div>
      </div>
      <Msg tone={msg?.tone}>{msg?.text}</Msg>
      <button type="submit" className="btn btn-primary btn-sm" disabled={send.isPending}>{send.isPending ? "Saving…" : "Save this week's answers"}</button>
    </form>
  );
}

function Report({ shopCode }) {
  const qc = useQueryClient();
  const [withComments, setWithComments] = useState(false);
  const [msg, setMsg] = useState(null);
  const dl = useMutation({
    mutationFn: () => api.pilotReport(withComments),
    onSuccess: (data) => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: `camtrack-pilot-${shopCode}.json` });
      a.click();
      URL.revokeObjectURL(url);
      setMsg({ tone: "ok", text: "Downloaded. Nothing was sent anywhere: you choose who gets this file." });
      qc.invalidateQueries({ queryKey: ["auditLogs"] });
    },
    onError: (e) => setMsg({ tone: "bad", text: e.message }),
  });
  return (
    <div className="space-y-2" data-testid="pilot-report">
      <h3 className="font-semibold">Pilot report</h3>
      <p className="text-sm text-ink-soft">The figures above as one file, with the shop shown as {shopCode} and cameras numbered, not named. No footage, people, e-mail addresses, camera addresses or passwords.</p>
      <label className="flex min-h-touch cursor-pointer items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 shrink-0" checked={withComments} onChange={(e) => setWithComments(e.target.checked)} />
        Include the written comments from the weekly questions
      </label>
      <Msg tone={msg?.tone}>{msg?.text}</Msg>
      <button type="button" className="btn btn-secondary btn-sm" disabled={dl.isPending} onClick={() => { setMsg(null); dl.mutate(); }}>
        {dl.isPending ? "Preparing…" : "Download pilot report"}</button>
    </div>
  );
}

function EndPilot() {
  const qc = useQueryClient();
  const [msg, setMsg] = useState(null);
  const end = useMutation({
    mutationFn: api.pilotEnd,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["pilot"] }); qc.invalidateQueries({ queryKey: ["pilotScorecard"] }); },
    onError: (e) => setMsg(e.message),
  });
  return (
    <div className="space-y-2">
      <Msg tone="bad">{msg}</Msg>
      <button type="button" className="btn btn-secondary btn-sm" disabled={end.isPending}
        onClick={() => { setMsg(null); if (window.confirm("End the pilot now? Use stops being recorded.")) end.mutate(); }}>
        {end.isPending ? "Ending…" : "End the pilot"}</button>
    </div>
  );
}

export default function PilotSettings() {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const role = me.data?.user?.role;
  const canSee = role === "owner" || role === "manager";
  const status = useQuery({ queryKey: ["pilot"], queryFn: api.pilotStatus, enabled: canSee });
  const hasPilot = (status.data?.history || []).length > 0;
  const card = useQuery({ queryKey: ["pilotScorecard"], queryFn: api.pilotScorecard, enabled: canSee && hasPilot });
  if (!canSee) return null;
  const isOwner = role === "owner";
  const active = status.data?.active;
  return (
    <Section id="pilot" title="Pilot programme"
      help="Try CamTrack for two weeks or more and measure what it does for your shop: alerts and how many were right, setup time, delivery time and use.">
      <div className="card space-y-6 p-4" data-testid="pilot-settings">
        {status.isLoading && <p className="text-sm text-ink-muted">Loading…</p>}
        {card.data && <Scorecard card={card.data} />}
        {active && <Checkin />}
        {hasPilot && isOwner && card.data && <Report shopCode={card.data.pilot.shop_code} />}
        {active && isOwner && <EndPilot />}
        {status.data && !active && <StartPilot status={status.data} isOwner={isOwner} />}
      </div>
    </Section>
  );
}
