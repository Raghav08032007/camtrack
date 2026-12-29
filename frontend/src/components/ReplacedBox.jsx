// Shown when a shop has a newer CamTrack box online while its cameras still belong to a silent, older one: the PC was
// replaced, or CamTrack was removed and installed again. One click moves the cameras. Renders nothing otherwise.
import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MonitorUp } from "lucide-react";
import { api } from "../api.js";
import { useLang } from "../i18n/index.jsx";

const LOCALE = { en: "en-IN", ta: "ta-IN", hi: "hi-IN" };

export default function ReplacedBox({ siteId = null }) {
  const { t, lang } = useLang();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["edge-agents"], queryFn: api.listAgents, refetchInterval: 30000 });
  const { data: sitesData } = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const move = useMutation({
    mutationFn: ({ fresh, old }) => api.replaceAgent(fresh.id, old.id),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["edge-agents"] });
      qc.invalidateQueries({ queryKey: ["cameras"] });
    },
  });
  const boxes = (data?.edge_agents || []).filter((a) => a.site_id && (!siteId || String(a.site_id) === String(siteId)));
  const pairs = boxes.filter((a) => !a.online && a.camera_count > 0).map((old) => ({
    old, fresh: boxes.filter((a) => a.online && a.site_id === old.site_id && a.id > old.id).sort((a, b) => b.id - a.id)[0],
  })).filter((p) => p.fresh);

  return pairs.map(({ old, fresh }) => (
    <section key={old.id} className="space-y-2 rounded-card border border-warn/30 bg-warn-soft p-4" data-testid="replaced-box">
      <p className="flex items-start gap-2 font-semibold text-warn">
        <MonitorUp aria-hidden="true" size={20} className="mt-0.5 shrink-0" />
        {t("box.title", { site: (sitesData?.sites || []).find((s) => s.id === old.site_id)?.name || old.name })}
      </p>
      <p className="text-sm text-ink">
        {t("box.body", {
          n: old.camera_count,
          when: new Date(old.offline_since || old.created_at).toLocaleString(LOCALE[lang] || "en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
        })}
      </p>
      <p className="text-sm text-ink-soft">{t("box.note")}</p>
      {move.isError && <p role="alert" className="text-sm font-medium text-danger">{move.error.message}</p>}
      <button type="button" className="btn btn-sm btn-primary" disabled={move.isPending} onClick={() => move.mutate({ fresh, old })}>
        {move.isPending ? t("box.moving") : t("box.move")}
      </button>
    </section>
  ));
}
