// Today: the owner's home. Answers, in order: is everything working, what needs me, what changed since yesterday,
// and do alerts reach me. Every number comes from the API (no estimates); see docs/plan-v2/PHASE5_DESIGN.md.
import React from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BellOff, Camera, CheckCircle2, Plus, ThumbsDown, ThumbsUp, XCircle } from "lucide-react";
import { api } from "../api.js";
import ReplacedBox from "../components/ReplacedBox.jsx";
import ProtectedMedia from "../components/ProtectedMedia.jsx";
import { CameraStatus, EmptyState, ErrorState, Section, SeverityBadge, Skeleton } from "../components/ui.jsx";
import { useLang, useTypeLabel } from "../i18n/index.jsx";

const LOCALE = { en: "en-IN", ta: "ta-IN", hi: "hi-IN" };

function shiftDay(iso, days) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function StatusLine({ cameras, needLook, loading, failed }) {
  const { t } = useLang();
  if (loading) return <Skeleton className="h-16 w-full" />;
  if (failed) {
    // Never say "no cameras" when we simply could not ask.
    return (
      <div className="flex items-start gap-3 rounded-card border border-line bg-surface px-4 py-4 text-ink-soft sm:px-5" role="status" data-testid="status-line">
        <AlertTriangle aria-hidden="true" size={24} className="mt-0.5 shrink-0" />
        <p className="text-lg font-semibold leading-snug text-ink sm:text-xl">{t("status.unknown")}</p>
      </div>
    );
  }
  const n = cameras.length;
  const down = cameras.filter((c) => c.status !== "online").length;
  const [Icon, tone] = n === 0 ? [Camera, "border-line bg-surface text-ink-soft"] : down > 0 ? [XCircle, "border-danger/30 bg-danger-soft text-danger"]
    : needLook > 0 ? [AlertTriangle, "border-warn/30 bg-warn-soft text-warn"] : [CheckCircle2, "border-ok/30 bg-ok-soft text-ok"];
  const camText = n === 0 ? t("status.noCameras") : down > 0 ? t("status.someDown", { down, n })
    : n === 1 ? t("status.oneGood") : t("status.allGood", { n });
  const lookText = n === 0 ? t("status.addFirst") : needLook === 1 ? t("status.oneNeedLook")
    : needLook > 1 ? t("status.needLook", { k: needLook }) : t("status.nothing");
  return (
    <div className={`flex items-start gap-3 rounded-card border px-4 py-4 sm:px-5 ${tone}`} role="status" data-testid="status-line">
      <Icon aria-hidden="true" size={24} className="mt-0.5 shrink-0" />
      <p className="text-lg font-semibold leading-snug text-ink sm:text-xl">{camText} {lookText}</p>
    </div>
  );
}

function AlertCard({ evt, onRate, busy }) {
  const { t, lang } = useLang();
  const typeLabel = useTypeLabel();
  return (
    <li className="card space-y-3 p-3" data-testid="needs-look-item">
      <div className="flex gap-3">
      <Link to={`/events?event=${evt.id}`} className="relative block h-20 w-28 shrink-0 overflow-hidden rounded-control bg-ink/90"
        aria-label={`${t("common.watch")}: ${typeLabel(evt.type, evt.label)}, ${evt.camera_name || ""}`}>
        {evt.snapshot_url ? <ProtectedMedia url={evt.snapshot_url} alt="" className="h-full w-full object-cover" />
          : <span className="flex h-full items-center justify-center text-ink-muted"><Camera aria-hidden="true" size={20} /></span>}
      </Link>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={evt.severity} />
          <time className="text-sm text-ink-muted" dateTime={evt.occurred_at}>
            {new Date(evt.occurred_at).toLocaleTimeString(LOCALE[lang] || "en-IN", { hour: "2-digit", minute: "2-digit" })}
          </time>
        </div>
        <p className="mt-1 truncate font-medium">{typeLabel(evt.type, evt.label)}</p>
        <p className="truncate text-sm text-ink-soft">{evt.camera_name}</p>
      </div>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <button type="button" disabled={busy} onClick={() => onRate(evt.id, "up")} className="btn btn-sm btn-secondary">
          <ThumbsUp aria-hidden="true" size={16} /> {t("common.useful")}
        </button>
        <button type="button" disabled={busy} onClick={() => onRate(evt.id, "down")} className="btn btn-sm btn-secondary">
          <ThumbsDown aria-hidden="true" size={16} /> {t("common.falseAlarm")}
        </button>
      </div>
    </li>
  );
}

function Count({ label, value, before, testid }) {
  const { t } = useLang();
  return (
    <div className="card p-4" data-testid={testid}>
      <p className="text-sm text-ink-muted">{label}</p>
      <p className="mt-1 text-3xl font-bold tabular-nums">{value ?? "–"}</p>
      {before != null && <p className="text-sm text-ink-muted">{t("today.yesterday", { n: before })}</p>}
    </div>
  );
}

export default function TodayPage() {
  const { t, lang } = useLang();
  const qc = useQueryClient();
  const typeLabel = useTypeLabel();
  const camsQ = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras, refetchInterval: 30000 });
  const repQ = useQuery({ queryKey: ["periodReport", "day", ""], queryFn: () => api.periodReport("day"), refetchInterval: 60000 });
  const start = repQ.data?.report?.start;
  const firstDay = repQ.data?.report?.first_day;
  const yQ = useQuery({ queryKey: ["periodReport", "day", firstDay && shiftDay(firstDay, -1)],
    queryFn: () => api.periodReport("day", shiftDay(firstDay, -1)), enabled: Boolean(firstDay) });
  const lookQ = useQuery({
    queryKey: ["events", "needs-look", start],
    queryFn: () => api.listEvents({ severity: "high,critical", feedback: "unrated", start, limit: "5" }),
    enabled: Boolean(start), refetchInterval: 15000,
  });
  const latestQ = useQuery({ queryKey: ["events", "latest"], queryFn: () => api.listEvents({ limit: "6" }), refetchInterval: 15000 });
  const chanQ = useQuery({ queryKey: ["alertChannels"], queryFn: api.listAlertChannels });
  const regQ = useQuery({ queryKey: ["feature-registry"], queryFn: api.featureRegistry, staleTime: 60000 });

  const rate = useMutation({
    mutationFn: ({ id, feedback }) => api.feedbackEvent(id, feedback),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: ["periodReport"] });
    },
  });

  const cameras = camsQ.data?.cameras || [];
  const rep = repQ.data?.report;
  const yRep = yQ.data?.report;
  const needLook = lookQ.data?.total ?? 0;
  const noChannel = chanQ.data && !(chanQ.data.channels || []).some((c) => c.enabled && c.ready);

  return (
    <div className="space-y-6">
      <h1 className="sr-only">{t("today.title")}</h1>
      <StatusLine cameras={cameras} needLook={needLook} failed={camsQ.isError} loading={camsQ.isLoading || (Boolean(start) && lookQ.isLoading)} />
      <ReplacedBox />
      <Link to="/suggestions" className="card flex flex-wrap items-center justify-between gap-3 p-4 hover:border-brand/40">
        <span><span className="font-semibold">Business advisor</span><span className="block text-sm text-ink-soft">Set your business goals and see what your camera data suggests.</span></span>
        <span className="text-sm font-medium text-brand">{t("nav.suggestions")} &rarr;</span>
      </Link>

      {noChannel && cameras.length > 0 && !camsQ.isError && (
        <div className="flex flex-wrap items-center gap-3 rounded-card border border-warn/30 bg-warn-soft p-4 text-warn">
          <BellOff aria-hidden="true" size={20} />
          <p className="flex-1 text-sm font-medium">{t("today.noChannel")}</p>
          <Link to="/settings" className="btn btn-sm btn-secondary">{t("today.connectAlerts")}</Link>
        </div>
      )}

      <Section id="needs" title={t("today.needsLook")} help={t("today.needsLookHelp")}
        action={needLook > 5 && <Link to="/events" className="btn btn-sm btn-ghost">{t("today.seeAll")} ({needLook})</Link>}>
        {lookQ.isLoading && start ? <Skeleton className="h-24 w-full" /> : lookQ.isError ? <ErrorState onRetry={() => lookQ.refetch()} /> :
          (lookQ.data?.events || []).length === 0 ? (
            <EmptyState icon={CheckCircle2} title={t("today.noAlerts")} />
          ) : (
            <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {lookQ.data.events.map((e) => (
                <AlertCard key={e.id} evt={e} busy={rate.isPending} onRate={(id, feedback) => rate.mutate({ id, feedback })} />
              ))}
            </ul>
          )}
      </Section>

      <Section id="cams" title={t("today.cameras")}
        action={<Link to="/cameras/new" className="btn btn-sm btn-ghost"><Plus aria-hidden="true" size={16} /> {t("today.addCamera")}</Link>}>
        {camsQ.isLoading ? <Skeleton className="h-14 w-full" /> : camsQ.isError ? <ErrorState onRetry={() => camsQ.refetch()} /> : cameras.length === 0 ? (
          <EmptyState icon={Camera} title={t("status.noCameras")}
            action={<Link to="/cameras/new" className="btn btn-primary">{t("today.addCamera")}</Link>} />
        ) : (
          <ul className="flex gap-3 overflow-x-auto rounded-control pb-1" data-testid="camera-strip" tabIndex={0} aria-label={t("today.cameras")}>
            {cameras.map((c) => (
              <li key={c.id} className="card w-44 shrink-0 p-3 sm:w-52" title={c.name}>
                <p className="truncate font-medium">{c.name}</p>
                <div className="mt-1"><CameraStatus status={c.status} /></div>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section id="counts" title={t("today.counts")}
        action={<Link to="/reports" className="btn btn-sm btn-ghost">{t("today.fullReport")}</Link>}>
        {repQ.isError ? <ErrorState onRetry={() => repQ.refetch()} /> : (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            <Count testid="count-events" label={t("today.events")} value={rep?.total_events} before={yRep?.total_events} />
            <Count testid="count-alerts" label={t("today.alertsSent")} value={rep?.alerts.messages_sent} before={yRep?.alerts.messages_sent} />
            <Count testid="count-false" label={t("today.falseAlarms")} value={rep?.feedback.false_alarm} before={yRep?.feedback.false_alarm} />
          </div>
        )}
      </Section>

      <Section id="latest" title={t("today.latest")} action={<Link to="/events" className="btn btn-sm btn-ghost">{t("today.seeAll")}</Link>}>
        {latestQ.isLoading ? <Skeleton className="h-20 w-full" /> : (latestQ.data?.events || []).length === 0 ? (
          <EmptyState title={t("today.noEvents")} />
        ) : (
          <ul className="divide-y divide-line card">
            {latestQ.data.events.map((e) => (
              <li key={e.id}>
                <Link to={`/events?event=${e.id}`} className="flex min-h-touch items-center gap-3 px-4 py-2 hover:bg-canvas">
                  <time className="shrink-0 whitespace-nowrap text-sm tabular-nums text-ink-muted" dateTime={e.occurred_at}>
                    {new Date(e.occurred_at).toLocaleTimeString(LOCALE[lang] || "en-IN", { hour: "2-digit", minute: "2-digit" })}
                  </time>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{typeLabel(e.type, e.label)}</span>
                    <span className="block truncate text-sm text-ink-muted">{e.camera_name}</span>
                  </span>
                  <SeverityBadge severity={e.severity} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {regQ.data && !(regQ.data.counts?.REAL > 0) && <p className="text-sm text-ink-muted">{t("today.testing")}</p>}
      {t("common.reviewNote") && <p className="text-xs text-ink-muted">{t("common.reviewNote")}</p>}
    </div>
  );
}
