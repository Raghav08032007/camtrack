// Labs: everything that works in our tests but is not proven on real cameras (MASTER_PLAN status gates).
// Each card links to a screen that keeps its old address, so bookmarks still work.
import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Factory, Film, ScanEye, ShoppingBag, UtensilsCrossed, Wrench } from "lucide-react";
import { api } from "../api.js";
import LabsReportTools from "../components/LabsReportTools.jsx";
import { LabsBadge, PageHeader } from "../components/ui.jsx";
import { useLang } from "../i18n/index.jsx";

const TOOLS = [
  { to: "/retail", key: "retail", icon: ShoppingBag },
  { to: "/restaurant", key: "restaurant", icon: UtensilsCrossed },
  { to: "/industrial", key: "industrial", icon: Factory },
  { to: "/ops", key: "ops", icon: Wrench },
  { to: "/monitor", key: "monitor", icon: Activity },
  { to: "/tools", key: "tools", icon: ScanEye },
  { to: "/recording-tools", key: "recording", icon: Film },
];

export default function LabsPage() {
  const { t } = useLang();
  const { data: reg } = useQuery({ queryKey: ["feature-registry"], queryFn: api.featureRegistry, staleTime: 60000 });
  const disabled = new Set(reg?.disabled_routes || []);
  const tools = TOOLS.filter((x) => !disabled.has(x.to));
  return (
    <div className="space-y-8">
      <div>
        <PageHeader title={t("labs.title")} subtitle={t("labs.intro")} labs />
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="labs-tools">
          {tools.map((x) => (
            <li key={x.to}>
              <Link to={x.to} className="card group flex h-full flex-col gap-2 p-4 hover:border-brand/40">
                <div className="flex items-center justify-between gap-2">
                  <x.icon aria-hidden="true" size={22} className="text-ink-soft" />
                  <LabsBadge />
                </div>
                <p className="font-semibold">{t(`labs.${x.key}`)}</p>
                <p className="flex-1 text-sm text-ink-soft">{t(`labs.${x.key}Desc`)}</p>
                <span className="inline-flex items-center gap-1 text-sm font-medium text-brand">
                  {t("labs.open")} <ArrowRight aria-hidden="true" size={16} className="transition-transform group-hover:translate-x-0.5" />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
      <section aria-labelledby="labs-reports" className="space-y-3">
        <h2 id="labs-reports" className="section-title">{t("labs.reportTools")}</h2>
        <LabsReportTools />
      </section>
    </div>
  );
}
