// Phase 5 building blocks. Styles come from the tokens in src/index.css; see docs/plan-v2/PHASE5_DESIGN.md.
import React from "react";
import { AlertTriangle, FlaskConical, RefreshCw } from "lucide-react";
import { useLang } from "../i18n/index.jsx";

export function PageHeader({ title, subtitle, actions, labs = false }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
          {labs && <LabsBadge />}
        </div>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-ink-soft sm:text-base">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function LabsBadge({ withText = false }) {
  const { t } = useLang();
  return (
    <span className="badge badge-labs" title={t("labs.explain")}>
      <FlaskConical aria-hidden="true" size={14} />
      {t("labs.tag")}
      {withText && <span className="font-normal">· {t("labs.explain")}</span>}
      {!withText && <span className="sr-only">: {t("labs.explain")}</span>}
    </span>
  );
}

const CAMERA_TONE = { online: "badge-ok", offline: "badge-danger", degraded: "badge-warn" };

export function CameraStatus({ status }) {
  const { t } = useLang();
  const key = ["online", "offline", "degraded"].includes(status) ? status : "unknown";
  return (
    <span className={`badge ${CAMERA_TONE[key] || "badge-neutral"}`}>
      <span aria-hidden="true" className="h-2 w-2 rounded-full bg-current" />
      {t(`cam.${key}`)}
    </span>
  );
}

const SEV_TONE = { critical: "badge-danger", high: "badge-danger", medium: "badge-warn", low: "badge-neutral" };

export function SeverityBadge({ severity }) {
  const { t } = useLang();
  return <span className={`badge ${SEV_TONE[severity] || "badge-neutral"}`}>{t(`sev.${severity}`)}</span>;
}

export function EmptyState({ icon: Icon, title, children, action }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-card border border-dashed border-line bg-surface p-5">
      {Icon && <Icon aria-hidden="true" size={22} className="text-ink-muted" />}
      <p className="font-medium text-ink">{title}</p>
      {children && <p className="text-sm text-ink-soft">{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ onRetry, message }) {
  const { t } = useLang();
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-soft p-4 text-danger">
      <AlertTriangle aria-hidden="true" size={18} />
      <p className="text-sm font-medium">{message || t("common.error")}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn btn-sm btn-danger">
          <RefreshCw aria-hidden="true" size={14} /> {t("common.retry")}
        </button>
      )}
    </div>
  );
}

export function Skeleton({ className = "h-5 w-full" }) {
  return <div aria-hidden="true" className={`skeleton ${className}`} />;
}

export function Section({ title, help, action, children, id }) {
  const hid = id ? `${id}-title` : undefined;
  return (
    <section aria-labelledby={hid} className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 id={hid} className="section-title">{title}</h2>
          {help && <p className="text-sm text-ink-muted">{help}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
