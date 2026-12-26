// Reports: calendar day or week in the shop's own time zone. Its events are exactly the Alerts & Clips events for
// the same window ("Open these events" opens that window), so the two pages never disagree. Unproven report extras
// (copilot, leakage score, highlights reel, WhatsApp preview) live in Labs: components/LabsReportTools.jsx.
import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { api } from "../api.js";
import { ErrorState, PageHeader, Skeleton } from "../components/ui.jsx";
import { useLang } from "../i18n/index.jsx";

const CHANNEL_NAME = { telegram: "Telegram", email: "Email", web_push: "Browser", none: "—" };

function shiftDay(iso, days) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function Stat({ label, value, children, testid }) {
  return (
    <div className="rounded-control bg-canvas p-3">
      <p className="text-sm text-ink-muted">{label}</p>
      <p className="text-2xl font-bold tabular-nums" data-testid={testid}>{value}</p>
      {children}
    </div>
  );
}

function Rows({ items, empty }) {
  if (!items.length) return <p className="text-sm text-ink-muted">{empty}</p>;
  return (
    <ul className="divide-y divide-line text-sm">
      {items.map(([k, label, value]) => (
        <li key={k} className="flex justify-between gap-3 py-1.5"><span className="min-w-0 truncate">{label}</span><b className="tabular-nums">{value}</b></li>
      ))}
    </ul>
  );
}

function PeriodReportPanel() {
  const { t } = useLang();
  const [params, setParams] = useSearchParams();
  const period = params.get("period") === "week" ? "week" : "day";
  const day = /^\d{4}-\d{2}-\d{2}$/.test(params.get("date") || "") ? params.get("date") : "";
  const update = (next) => {
    const merged = { period, date: day, ...next };
    const out = {};
    if (merged.period === "week") out.period = "week";
    if (merged.date) out.date = merged.date;
    setParams(out, { replace: true });
  };
  const setPeriod = (p) => update({ period: p });
  const setDay = (d) => update({ date: d });
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["periodReport", period, day],
    queryFn: () => api.periodReport(period, day),
    refetchInterval: 60000,
  });
  const r = data?.report;
  const step = period === "week" ? 7 : 1;
  const maxHour = r ? Math.max(1, ...r.detections_by_local_hour) : 1;
  const busyHours = r ? r.detections_by_local_hour.map((n, h) => [h, n]).filter(([, n]) => n > 0) : [];
  return (
    <section aria-labelledby="period-h" className="card card-pad">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="period-h" className="section-title">{period === "day" ? t("rep.daily") : t("rep.weekly")}</h2>
          {r && <p className="text-sm text-ink-muted">{period === "day" ? r.first_day : `${r.first_day} – ${r.last_day}`} · {r.timezone}</p>}
          {r && !r.complete && <p className="mt-1 text-sm text-warn">{t("rep.notFinished")}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label={t("rep.period")} className="flex rounded-control border border-line p-0.5">
            {["day", "week"].map((p) => (
              <button key={p} type="button" onClick={() => setPeriod(p)} aria-pressed={period === p}
                className={`min-h-[40px] rounded-[6px] px-4 text-sm font-medium ${period === p ? "bg-brand text-white" : "text-ink-soft"}`}>
                {p === "day" ? t("rep.day") : t("rep.week")}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1">
            <button type="button" onClick={() => r && setDay(shiftDay(r.first_day, -step))} className="btn btn-secondary min-w-touch px-2" aria-label={t("rep.earlier")}>
              <ChevronLeft aria-hidden="true" size={18} />
            </button>
            <input type="date" value={day || r?.first_day || ""} onChange={(e) => setDay(e.target.value)} aria-label={t("rep.date")} className="input w-auto" />
            <button type="button" onClick={() => r && setDay(shiftDay(r.first_day, step))} className="btn btn-secondary min-w-touch px-2" aria-label={t("rep.later")}>
              <ChevronRight aria-hidden="true" size={18} />
            </button>
          </div>
          {r && (
            <button type="button" className="btn btn-secondary"
              onClick={() => api.downloadBlob(`/reports/period?period=${period}&date=${r.first_day}&format=csv`, `camtrack_${period}_${r.first_day}.csv`)}>
              <Download aria-hidden="true" size={16} /> {t("rep.csv")}
            </button>
          )}
        </div>
      </div>
      {isLoading && <Skeleton className="mt-4 h-40 w-full" />}
      {error && <div className="mt-4"><ErrorState message={error.message} onRetry={() => refetch()} /></div>}
      {r && (
        <div className="mt-5 space-y-6" data-testid="period-report">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Stat label={t("rep.allEvents")} value={r.total_events} testid="period-total">
              <Link to={`/events?start=${encodeURIComponent(r.start)}&end=${encodeURIComponent(r.end)}`} className="text-sm font-medium text-brand underline-offset-2 hover:underline">
                {t("rep.openEvents")}
              </Link>
            </Stat>
            {Object.entries(r.by_kind).map(([k, n]) => <Stat key={k} label={t(`kind.${k}`) === `kind.${k}` ? k : t(`kind.${k}`)} value={n} />)}
          </div>
          <div className="grid gap-6 lg:grid-cols-3">
            <div>
              <h3 className="mb-1 text-sm font-semibold text-ink-soft">{t("rep.byType")}</h3>
              <Rows empty={t("rep.nothing")} items={r.by_type.map((x) => [x.type, x.label, x.count])} />
            </div>
            <div>
              <h3 className="mb-1 text-sm font-semibold text-ink-soft">{t("rep.byCamera")}</h3>
              <Rows empty={t("rep.nothing")} items={r.by_camera.map((c) => [c.camera_id, c.camera, c.count])} />
              <h3 className="mb-1 mt-4 text-sm font-semibold text-ink-soft">{t("rep.uptime")}</h3>
              <Rows empty={t("rep.nothing")} items={r.camera_uptime.map((c) => [c.camera_id, c.camera, c.online_pct == null ? t("rep.noData") : `${c.online_pct}%`])} />
            </div>
            <div>
              <h3 className="mb-1 text-sm font-semibold text-ink-soft">{t("rep.alerts")}</h3>
              <p className="text-sm">{t("rep.messages", { m: r.alerts.messages_sent, e: r.alerts.events_alerted })}</p>
              <Rows empty="" items={Object.entries(r.alerts.by_channel).map(([ch, v]) => [ch, CHANNEL_NAME[ch] || ch,
                [t("rep.sent", { s: v.sent }), v.failed ? t("rep.failed", { f: v.failed }) : "", v.latency_s.median != null ? t("rep.median", { s: v.latency_s.median }) : ""].filter(Boolean).join(" · ")])} />
              <p className="mt-3 text-sm">{t("rep.ratings", { u: r.feedback.useful, f: r.feedback.false_alarm, n: r.feedback.unrated })}</p>
            </div>
          </div>
          <div>
            <h3 className="text-sm font-semibold text-ink-soft" id="hour-h">{t("rep.byHour")}</h3>
            <div className="mt-2 flex h-24 items-end gap-0.5" aria-hidden="true">
              {r.detections_by_local_hour.map((n, h) => (
                <div key={h} title={`${String(h).padStart(2, "0")}:00 · ${n}`} className="flex-1 rounded-t-sm bg-brand/70"
                  style={{ height: `${(n / maxHour) * 100}%`, minHeight: n ? 2 : 0 }} />
              ))}
            </div>
            <div className="flex justify-between text-xs text-ink-muted" aria-hidden="true"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></div>
            <ul className="sr-only" aria-labelledby="hour-h">
              {busyHours.length === 0 ? <li>{t("rep.nothing")}</li>
                : busyHours.map(([h, n]) => <li key={h}>{String(h).padStart(2, "0")}:00 – {n}</li>)}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}

export default function OwnerReportPage() {
  const { t } = useLang();
  return (
    <div>
      <PageHeader title={t("rep.title")} subtitle={t("rep.subtitle")} />
      <PeriodReportPanel />
    </div>
  );
}
