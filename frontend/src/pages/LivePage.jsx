// Live: every camera, watched on demand. Nothing streams until the owner taps Watch, which keeps phone data use and
// the shop PC's load low; a watched camera takes the full width.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Camera, Play, Square } from "lucide-react";
import { api } from "../api.js";
import LiveView from "../components/LiveView.jsx";
import { CameraStatus, EmptyState, ErrorState, PageHeader, Skeleton } from "../components/ui.jsx";
import { useLang } from "../i18n/index.jsx";

// Remembered on this phone. Starts on when the phone asks sites to save data (Android "Data Saver").
function initialSaver() {
  const saved = localStorage.getItem("ct_data_saver");
  if (saved !== null) return saved === "1";
  return Boolean(navigator.connection?.saveData);
}

export default function LivePage() {
  const { t } = useLang();
  const [watching, setWatching] = useState(() => new Set());
  const [saver, setSaver] = useState(initialSaver);
  const flipSaver = () => setSaver((on) => { localStorage.setItem("ct_data_saver", on ? "0" : "1"); return !on; });
  const camsQ = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras, refetchInterval: 30000 });
  const cameras = camsQ.data?.cameras || [];
  const toggle = (id) => setWatching((cur) => {
    const next = new Set(cur);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  return (
    <div>
      <PageHeader title={t("live.title")} subtitle={t("live.help")} />
      <label className="mb-3 flex min-h-touch w-fit items-center gap-2 text-sm" htmlFor="data-saver">
        <input id="data-saver" type="checkbox" checked={saver} onChange={flipSaver} />
        <span><span className="font-medium">Save mobile data</span>
          <span className="text-ink-muted"> · smaller picture, about once a second</span></span>
      </label>
      {camsQ.isError && <ErrorState onRetry={() => camsQ.refetch()} />}
      {camsQ.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="aspect-video w-full" />)}
        </div>
      ) : cameras.length === 0 ? (
        <EmptyState icon={Camera} title={t("live.noCameras")}
          action={<Link to="/cameras/new" className="btn btn-primary">{t("today.addCamera")}</Link>} />
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="live-grid">
          {cameras.map((c) => {
            const on = watching.has(c.id);
            return (
              <li key={c.id} className={`card overflow-hidden ${on ? "sm:col-span-2 lg:col-span-3" : ""}`} data-testid={`live-tile-${c.id}`}>
                {on ? (
                  <LiveView cameraId={c.id} cameraName={c.name} saver={saver} />
                ) : (
                  <button type="button" onClick={() => toggle(c.id)}
                    className="flex aspect-video w-full flex-col items-center justify-center gap-2 bg-ink text-white/90 hover:bg-ink/90"
                    aria-label={`${t("live.watch")}: ${c.name}`}>
                    <Play aria-hidden="true" size={32} />
                    <span className="text-sm font-medium">{t("live.watch")}</span>
                  </button>
                )}
                <div className="flex items-center justify-between gap-2 p-3">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{c.name}</p>
                    <CameraStatus status={c.status} />
                  </div>
                  {on && (
                    <button type="button" onClick={() => toggle(c.id)} className="btn btn-sm btn-secondary">
                      <Square aria-hidden="true" size={14} /> {t("live.stop")}
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
