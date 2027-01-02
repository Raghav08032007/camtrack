// Search in alert photos: what they show and what is written in them (backend/app/picture_search.py).
import React from "react";
import { Check, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";
import { useLang } from "../i18n/index.jsx";
import ProtectedMedia from "./ProtectedMedia.jsx";

const LOCALE = { en: "en-IN", ta: "ta-IN", hi: "hi-IN" };

export default function PhotoResults({ q, onOpen }) {
  const { t, lang } = useLang();
  const when = (iso) => new Date(iso).toLocaleString(LOCALE[lang], { dateStyle: "medium", timeStyle: "short" });
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const role = me.data?.user?.role;
  const allowed = ["owner", "manager"].includes(role);
  const st = useQuery({ queryKey: ["photoSearchStatus"], queryFn: api.photoSearchStatus, enabled: allowed,
    refetchInterval: (query) => (query.state.data?.waiting ? 10000 : false) });
  const on = Boolean(st.data?.installed && st.data?.enabled);
  const res = useQuery({ queryKey: ["photoSearch", q, st.data?.ready], queryFn: () => api.photoSearch(q), enabled: on,
    placeholderData: (prev, query) => (query?.queryKey[1] === q ? prev : undefined) });
  const set = useMutation({ mutationFn: api.setPhotoSearch, onSuccess: (data) => qc.setQueryData(["photoSearchStatus"], data) });
  const mark = useMutation({
    mutationFn: ({ id, relevant }) => api.markSearchResult(q, id, relevant),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["photoSearch", q] }); qc.invalidateQueries({ queryKey: ["searchPrecision"] }); },
  });
  if (!allowed || !st.data?.installed) return null;
  const owner = role === "owner";
  const d = res.data;
  return (
    <section aria-labelledby="photo-results-title" className="space-y-3" data-testid="photo-results">
      <h2 id="photo-results-title" className="text-lg font-semibold">{t("photos.title")}</h2>
      {!on && <div className="card space-y-3 p-4 text-sm">
        <p>{t("photos.about")}</p>
        <p className="text-ink-soft">{t("photos.privacy")}</p>
        {owner ? <button type="button" className="btn btn-primary" disabled={set.isPending} onClick={() => set.mutate(true)}>{t("photos.turnOn")}</button>
          : <p className="text-ink-soft">{t("photos.askOwner")}</p>}
      </div>}
      {set.isError && <p role="alert" className="text-sm text-danger">{set.error.message}</p>}
      {on && <>
        {st.data.waiting > 0 && <p role="status" className="text-sm text-ink-soft" data-testid="photos-waiting">
          {t("photos.waiting", { ready: st.data.ready, photos: st.data.photos })}</p>}
        {res.isLoading && <p className="text-sm text-ink-muted">{t("photos.looking")}</p>}
        {res.isError && <p role="alert" className="text-sm text-danger">{res.error.message}</p>}
        {d && <div className="flex flex-wrap items-center gap-2 text-sm">
          {d.chips.map((c) => <span key={c.label} className="badge badge-info">{c.label}</span>)}
          <span data-testid="photos-count">{d.events.length ? t("photos.found", { n: d.events.length }) : d.words ? t("photos.none", { words: d.words }) : t("photos.noWords")}</span>
        </div>}
        {d?.capped && <p className="text-xs text-ink-muted">{t("photos.capped", { n: d.checked })}</p>}
        {d?.events.length > 0 && <>
          <p className="text-xs text-ink-muted">{t("photos.guess")}</p>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {d.events.map((e) => (
              <li key={e.id} className="card overflow-hidden" data-testid="photo-result">
                <button type="button" className="block w-full text-left" onClick={() => onOpen(e)}>
                  <ProtectedMedia url={e.snapshot_url} alt="" className="aspect-video w-full bg-slate-900 object-contain" />
                  <span className="block p-3 text-sm">
                    <span className="font-medium">{e.label}</span>
                    <span className="text-ink-soft"> · {e.camera_name} · <time dateTime={e.occurred_at}>{when(e.occurred_at)}</time></span>
                    {e.text_found && <span className="mt-1 block text-ink-soft">{t("photos.written")} <q className="font-mono">{e.text_found}</q></span>}
                  </span>
                </button>
                <div role="group" aria-label={t("photos.rate", { what: `${e.camera_name}, ${when(e.occurred_at)}` })} className="flex gap-2 px-3 pb-3">
                  {[[true, t("photos.right"), Check], [false, t("photos.wrong"), X]].map(([val, label, Icon]) => (
                    <button key={label} type="button" aria-pressed={e.search_mark === val} disabled={mark.isPending}
                      onClick={() => mark.mutate({ id: e.id, relevant: e.search_mark === val ? null : val })}
                      className={`btn btn-sm border ${e.search_mark === val ? (val ? "border-ok bg-ok text-white" : "border-danger bg-danger text-white") : "border-line bg-surface text-ink"}`}>
                      <Icon aria-hidden="true" size={14} /> {label}
                    </button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </>}
        {owner && <button type="button" className="btn btn-ghost btn-sm" disabled={set.isPending}
          onClick={() => window.confirm(t("photos.offConfirm")) && set.mutate(false)}>{t("photos.turnOff")}</button>}
      </>}
    </section>
  );
}
