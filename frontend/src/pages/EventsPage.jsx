import ProtectedMedia from "../components/ProtectedMedia.jsx";
import PhotoResults from "../components/PhotoResults.jsx";
import { PageHeader } from "../components/ui.jsx";
import { Check, Download, FolderOpen, MessageCircle, Play, Search, SlidersHorizontal, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useAssistant } from "../components/AssistantPanel.jsx";
import { useLang } from "../i18n/index.jsx";
import React, { useMemo, useState } from "react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../api.js";

const EMPTY_FILTERS = { camera_id: "", types: "", severity: "", feedback: "", from: "", to: "" };
const SEVERITY_COLOURS = { critical: "bg-rose-600", high: "bg-rose-500", medium: "bg-amber-500", low: "bg-sky-500" };
const STATUS_COLOURS = { online: "bg-emerald-200", offline: "bg-slate-300", degraded: "bg-amber-200", unknown: "bg-slate-100" };

// <input type="datetime-local"> holds local time; the server wants ISO with a zone.
const toIso = (local) => (local ? new Date(local).toISOString() : "");
const pad = (n) => String(n).padStart(2, "0");
const toLocalInput = (d) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const dayInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

function quickRange(kind) {
  const now = new Date();
  if (kind === "hour") return { from: toLocalInput(new Date(now.getTime() - 3600e3)), to: "" };
  if (kind === "today") return { from: toLocalInput(startOfDay(now)), to: "" };
  if (kind === "yesterday") return { from: toLocalInput(addDays(startOfDay(now), -1)), to: toLocalInput(startOfDay(now)) };
  return { from: toLocalInput(addDays(startOfDay(now), -6)), to: "" };
}

function FieldLabel({ id, label, children }) {
  return (
    <label htmlFor={id} className="flex flex-col gap-1 text-xs font-bold text-slate-600">
      {label}
      {children}
    </label>
  );
}

export default function EventsPage() {
  const { t } = useLang();
  const qc = useQueryClient();
  const [view, setView] = useState("list");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  // Phones: filters fold away so the events are on the first screen; the button says how many are on. Desktop: shown.
  const [showFilters, setShowFilters] = useState(() => window.matchMedia?.("(min-width: 1024px)").matches ?? true);
  const activeFilters = Object.values(filters).filter(Boolean).length;
  const [openEvent, setOpenEvent] = useState(null);
  const [footage, setFootage] = useState(null); // { cam, at }
  const [day, setDay] = useState(() => startOfDay(new Date()));
  const [searchParams, setSearchParams] = useSearchParams();
  // Phase 10: plain-language search. ?q= (from the assistant's links) opens with that search.
  const [activeQ, setActiveQ] = useState(() => searchParams.get("q") || "");
  React.useEffect(() => { setActiveQ(searchParams.get("q") || ""); }, [searchParams]);
  const runSearch = (text) => {
    const next = new URLSearchParams(searchParams);
    if (text) next.set("q", text); else next.delete("q");
    next.delete("event");
    setSearchParams(next);
  };

  // Links from alerts (?event=ID) open that event; links from reports (?start=&end=) show that exact window.
  React.useEffect(() => {
    const eventId = searchParams.get("event");
    if (eventId) {
      api.getEvent(eventId).then(setOpenEvent).catch(() => {});
    }
    const start = searchParams.get("start");
    const end = searchParams.get("end");
    if (start || end) {
      setFilters((f) => ({
        ...f,
        from: start ? toLocalInput(new Date(start)) : "",
        to: end ? toLocalInput(new Date(end)) : "",
      }));
      setView("list");
    }
  }, [searchParams]);

  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const { data: typesData } = useQuery({ queryKey: ["eventTypes"], queryFn: api.eventTypes });
  const { data: precisionData } = useQuery({ queryKey: ["learningPrecision"], queryFn: api.learningPrecision });

  const params = useMemo(
    () => ({
      camera_id: filters.camera_id,
      types: filters.types,
      severity: filters.severity,
      feedback: filters.feedback,
      start: toIso(filters.from),
      end: toIso(filters.to),
      limit: "30",
    }),
    [filters]
  );
  const eventsQuery = useInfiniteQuery({
    queryKey: ["events", params],
    queryFn: ({ pageParam }) => api.listEvents({ ...params, before: pageParam || "" }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor || undefined,
    refetchInterval: 15000,
    enabled: view === "list",
  });
  const timelineQuery = useQuery({
    queryKey: ["eventTimeline", day.toISOString(), filters.camera_id],
    queryFn: () =>
      api.eventTimeline({ start: day.toISOString(), end: addDays(day, 1).toISOString(), camera_id: filters.camera_id }),
    refetchInterval: 30000,
    enabled: view === "timeline",
  });

  const fbMut = useMutation({
    mutationFn: ({ id, feedback }) => api.feedbackEvent(id, feedback),
    onSuccess: (_d, vars) => {
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: ["eventTimeline"] });
      qc.invalidateQueries({ queryKey: ["learningPrecision"] });
      setOpenEvent((cur) => (cur && cur.id === vars.id ? { ...cur, feedback: vars.feedback } : cur));
    },
  });
  const caseMut = useMutation({
    mutationFn: (evt) => api.createCase({ event_id: evt.id, priority: evt.severity }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cases"] }),
  });

  const pages = eventsQuery.data?.pages || [];
  const events = pages.flatMap((p) => p.events || []);
  const total = pages[0]?.total ?? 0;
  const cameras = camsData?.cameras || [];
  const types = typesData?.types || [];
  const searchError = eventsQuery.error?.message;

  const openById = async (id) => {
    const evt = await api.getEvent(id);
    setOpenEvent(evt);
  };

  return (
    <div className="space-y-6">
      <PageHeader title={t("nav.alerts")} subtitle={t("ev.subtitle")}
        actions={precisionData && (
          <p className="rounded-control border border-line bg-surface px-3 py-2 text-sm">
            <span className="text-ink-muted">{t("ev.ratedCorrect")} </span>
            <b className="text-ok">{precisionData.precision_pct == null ? t("ev.notRated") : `${precisionData.precision_pct}%`}</b>
          </p>
        )} />

      <SmartSearchBox initial={activeQ} onSearch={runSearch} />
      {activeQ ? <>
        <SearchResults q={activeQ} onOpen={setOpenEvent} onClear={() => runSearch("")} />
        <PhotoResults q={activeQ} onOpen={setOpenEvent} />
      </> : <>
      <div role="group" aria-label="View" className="inline-flex rounded-control border border-slate-200 bg-white p-1 text-xs font-bold">
        {[["list", "List"], ["timeline", "Timeline"]].map(([key, label]) => (
          <button
            key={key}
            onClick={() => setView(key)}
            aria-pressed={view === key}
            className={`rounded-lg px-4 py-1.5 ${view === key ? "bg-slate-900 text-white" : "text-slate-600"}`}
          >
            {label}
          </button>
        ))}
      </div>

      {view === "list" && (
        <button type="button" className="btn btn-secondary lg:hidden" aria-expanded={showFilters}
          aria-controls="event-filters" onClick={() => setShowFilters((v) => !v)}>
          <SlidersHorizontal aria-hidden="true" size={16} /> Filters{activeFilters ? ` (${activeFilters} on)` : ""}
        </button>
      )}
      <div id="event-filters" className={`${showFilters || view === "timeline" ? "grid" : "hidden lg:grid"} gap-3 rounded-card border border-slate-200 p-4 sm:grid-cols-3 lg:grid-cols-6`}>
        <FieldLabel id="f-camera" label="Camera">
          <select id="f-camera" value={filters.camera_id} onChange={(e) => setFilters({ ...filters, camera_id: e.target.value })}
            className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
            <option value="">All cameras</option>
            {cameras.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </FieldLabel>
        {view === "list" && (
          <>
            <FieldLabel id="f-type" label="What happened">
              <select id="f-type" value={filters.types} onChange={(e) => setFilters({ ...filters, types: e.target.value })}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                <option value="">Everything</option>
                {types.map((t) => <option key={t.type} value={t.type}>{t.label} ({t.count})</option>)}
              </select>
            </FieldLabel>
            <FieldLabel id="f-sev" label="Severity">
              <select id="f-sev" value={filters.severity} onChange={(e) => setFilters({ ...filters, severity: e.target.value })}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                <option value="">Any</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </FieldLabel>
            <FieldLabel id="f-rating" label="Rating">
              <select id="f-rating" value={filters.feedback} onChange={(e) => setFilters({ ...filters, feedback: e.target.value })}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                <option value="">Any</option>
                <option value="unrated">Not rated yet</option>
                <option value="up">Rated correct</option>
                <option value="down">Rated wrong</option>
              </select>
            </FieldLabel>
            <FieldLabel id="f-from" label="From">
              <input id="f-from" type="datetime-local" value={filters.from} onChange={(e) => setFilters({ ...filters, from: e.target.value })}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs" />
            </FieldLabel>
            <FieldLabel id="f-to" label="To">
              <input id="f-to" type="datetime-local" value={filters.to} onChange={(e) => setFilters({ ...filters, to: e.target.value })}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs" />
            </FieldLabel>
            <div className="flex flex-wrap gap-2 sm:col-span-3 lg:col-span-6">
              {[["hour", "Last hour"], ["today", "Today"], ["yesterday", "Yesterday"], ["week", "Last 7 days"]].map(([k, label]) => (
                <button key={k} onClick={() => setFilters({ ...filters, ...quickRange(k) })}
                  className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-bold text-slate-700 hover:bg-slate-50">
                  {label}
                </button>
              ))}
              <button onClick={() => setFilters(EMPTY_FILTERS)}
                className="rounded-full px-3 py-1 text-xs font-bold text-slate-600 underline">Clear filters</button>
            </div>
          </>
        )}
        {view === "timeline" && (
          <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-5">
            <button onClick={() => setDay(addDays(day, -1))} aria-label="Previous day"
              className="rounded-control border border-slate-200 bg-white px-3 py-2 text-xs font-bold">◀</button>
            <FieldLabel id="f-day" label="Day">
              <input id="f-day" type="date" value={dayInput(day)}
                onChange={(e) => e.target.value && setDay(startOfDay(new Date(`${e.target.value}T00:00`)))}
                className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs" />
            </FieldLabel>
            <button onClick={() => setDay(addDays(day, 1))} aria-label="Next day"
              className="rounded-control border border-slate-200 bg-white px-3 py-2 text-xs font-bold">▶</button>
            <button onClick={() => setDay(startOfDay(new Date()))}
              className="rounded-control px-3 py-2 text-xs font-bold text-slate-600 underline">Today</button>
          </div>
        )}
      </div>

      {view === "list" ? (
        <EventList
          query={eventsQuery}
          events={events}
          total={total}
          error={searchError}
          onOpen={setOpenEvent}
          onRate={(id, feedback) => fbMut.mutate({ id, feedback })}
          onCase={(evt) => caseMut.mutate(evt)}
        />
      ) : (
        <Timeline query={timelineQuery} day={day} onOpen={openById} onWatch={(cam, at) => setFootage({ cam, at })} />
      )}
      </>}

      {footage && <FootagePlayer cam={footage.cam} at={footage.at} onClose={() => setFootage(null)} />}

      {openEvent && (
        <EventDetail
          evt={openEvent}
          onClose={() => setOpenEvent(null)}
          onRate={(feedback) => fbMut.mutate({ id: openEvent.id, feedback })}
          onCase={(evt) => caseMut.mutate(evt)}
        />
      )}
    </div>
  );
}

function SmartSearchBox({ initial, onSearch }) {
  const [text, setText] = useState(initial);
  React.useEffect(() => setText(initial), [initial]);
  return (
    <form role="search" className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); onSearch(text.trim()); }}>
      <label htmlFor="smart-search" className="sr-only">Search in plain words</label>
      <input id="smart-search" type="search" value={text} onChange={(e) => setText(e.target.value)} maxLength={200}
        placeholder="Search in plain words, e.g. trucks at the gate yesterday evening"
        className="input min-w-0 flex-1" autoComplete="off" enterKeyHint="search" />
      <button type="submit" className="btn btn-primary" disabled={!text.trim()}><Search aria-hidden="true" size={16} /> Search</button>
    </form>
  );
}

function SearchResults({ q, onOpen, onClear }) {
  const qc = useQueryClient();
  const res = useQuery({ queryKey: ["smartSearch", q], queryFn: () => api.smartSearch(q) });
  const mark = useMutation({
    mutationFn: ({ id, relevant }) => api.markSearchResult(q, id, relevant),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["smartSearch", q] }); qc.invalidateQueries({ queryKey: ["searchPrecision"] }); },
  });
  const prec = useQuery({ queryKey: ["searchPrecision"], queryFn: api.searchPrecision });
  if (res.isLoading) return <p className="p-6 text-sm text-ink-muted">Searching…</p>;
  if (res.isError) return <p role="alert" className="rounded-card border border-danger/30 bg-danger-soft p-4 text-sm text-danger">{res.error.message}</p>;
  const d = res.data;
  return (
    <section aria-label="Search results" className="space-y-4" data-testid="search-results">
      <div className="card space-y-2 p-4 text-sm">
        {d.understood.length > 0 && <div className="flex flex-wrap items-center gap-2">
          <span className="text-ink-muted">Searching for</span>
          {d.understood.map((c, i) => <span key={i} className="badge badge-info" data-testid="search-chip">{c.label}</span>)}
        </div>}
        {d.not_understood.length > 0 && <p className="text-ink-soft" data-testid="search-skipped">
          Not used (I could not match {d.not_understood.length === 1 ? "this word" : "these words"}): {d.not_understood.map((w) => `“${w}”`).join(", ")}</p>}
        {d.note && <p className="text-ink-soft">{d.note}</p>}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold tabular-nums" data-testid="search-total">{d.total} event{d.total === 1 ? "" : "s"} found
            {d.total > d.events.length && <span className="font-normal text-ink-muted"> · showing the latest {d.events.length}</span>}</p>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClear}><X aria-hidden="true" size={14} /> Clear search</button>
        </div>
        {d.capped && <p className="text-xs text-ink-muted">Only the newest {d.scanned} events in this time were checked. Add a time to search older ones.</p>}
      </div>
      {d.events.length > 0 && <>
        <p className="text-xs text-ink-muted">Mark results right or wrong: your marks measure how well search works for your shop
          {prec.data?.precision != null && <> (so far <b className="tabular-nums">{Math.round(prec.data.precision * 100)}%</b> right of <span className="tabular-nums">{prec.data.marked}</span> marked)</>}.</p>
        <ul className="card divide-y divide-line">
          {d.events.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 p-3 text-sm" data-testid="search-result">
              <button type="button" className="min-h-touch text-left" onClick={() => onOpen(e)}>
                <span className="font-medium">{e.label}</span>
                <span className="text-ink-soft"> · {e.camera_name} · <time dateTime={e.occurred_at}>{when(e.occurred_at)}</time></span>
                {e.plate && <span className="ml-2 font-mono text-xs">{e.meta_json?.plate_display || e.plate}</span>}
              </button>
              <div role="group" aria-label={`Was ${e.label} at ${when(e.occurred_at)} a right result?`} className="flex gap-2">
                {[[true, "Right", Check], [false, "Wrong", X]].map(([val, label, Icon]) => (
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
    </section>
  );
}

function RateButtons({ evt, onRate }) {
  // Same words as Today and Reports: "Correct" / "False alarm". The accessible name contains the visible word.
  return (
    <div className="grid grid-cols-2 gap-2">
      {[["up", ThumbsUp, "Correct", "Correct alert", "border-ok bg-ok"], ["down", ThumbsDown, "False alarm", "False alarm", "border-danger bg-danger"]].map(
        ([value, Icon, text, label, on]) => (
          <button key={value} type="button" onClick={() => onRate(value)} aria-label={label} aria-pressed={evt.feedback === value}
            className={`btn btn-sm border ${evt.feedback === value ? `${on} text-white` : "border-line bg-surface text-ink hover:bg-canvas"}`}>
            <Icon aria-hidden="true" size={16} /> {text}
          </button>
        )
      )}
    </div>
  );
}

const WHEN = { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" };
const when = (iso) => new Date(iso).toLocaleString(localStorage.getItem("ct_lang") === "ta" ? "ta-IN" : localStorage.getItem("ct_lang") === "hi" ? "hi-IN" : "en-IN", WHEN);

function EventList({ query, events, total, error, onOpen, onRate, onCase }) {
  if (error) {
    return <div role="alert" className="rounded-card border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">{error}</div>;
  }
  if (query.isLoading) return <div className="p-10 text-center text-slate-600">Loading events…</div>;
  if (events.length === 0) {
    return (
      <div className="rounded-card border border-slate-200 p-10 text-center text-sm text-slate-600">
        No events match these filters.
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <p className="text-xs font-bold text-slate-600" data-testid="events-count">
        Showing {events.length} of {total} event{total === 1 ? "" : "s"}
      </p>
      <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        {events.map((evt) => (
          <div key={evt.id} data-testid="event-card"
            className="flex flex-col justify-between overflow-hidden rounded-card border border-slate-200">
            <div className="relative aspect-video bg-slate-900">
              {evt.snapshot_url ? (
                <ProtectedMedia url={evt.snapshot_url} alt={evt.label || evt.type} className="h-full w-full object-cover" />
              ) : (
                <div className="flex h-full items-center justify-center text-sm text-slate-300">No snapshot</div>
              )}
              <span className="absolute left-3 top-3 rounded-full bg-white/90 px-2.5 py-0.5 text-xs font-bold text-indigo-700">
                {evt.label || evt.type} · {evt.severity}
              </span>
            </div>
            <div className="space-y-3 p-4">
              <div className="flex items-center justify-between text-xs text-slate-600">
                <span className="font-bold text-slate-800">{evt.camera_name || `Camera ${evt.camera_id}`}</span>
                <time dateTime={evt.occurred_at}>{when(evt.occurred_at)}</time>
              </div>
              <button type="button" onClick={() => onOpen(evt)} className="btn btn-sm btn-primary w-full">
                <Play aria-hidden="true" size={16} /> {evt.clip_url ? "Play clip" : "Details"}
              </button>
              <RateButtons evt={evt} onRate={(fb) => onRate(evt.id, fb)} />
            </div>
          </div>
        ))}
      </div>
      {query.hasNextPage && (
        <button onClick={() => query.fetchNextPage()} disabled={query.isFetchingNextPage}
          className="w-full rounded-card border border-slate-200 bg-white py-3 text-sm font-bold text-slate-700 hover:bg-slate-50">
          {query.isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
    </div>
  );
}

function Timeline({ query, day, onOpen, onWatch }) {
  if (query.isLoading) return <div className="p-10 text-center text-slate-600">Loading timeline…</div>;
  if (query.error) return <div role="alert" className="rounded-card bg-rose-50 p-4 text-sm text-rose-800">{query.error.message}</div>;
  const cams = query.data?.cameras || [];
  if (cams.length === 0) {
    return <div className="rounded-card border border-slate-200 p-10 text-center text-sm text-slate-600">No cameras added yet.</div>;
  }
  const t0 = day.getTime();
  const span = addDays(day, 1).getTime() - t0;
  const pos = (iso) => Math.min(100, Math.max(0, ((new Date(iso).getTime() - t0) / span) * 100));
  return (
    <div className="space-y-5 rounded-card border border-slate-200 p-4" data-testid="timeline">
      <div className="flex flex-wrap gap-4 text-xs text-slate-600">
        {[["bg-emerald-200", "Camera online"], ["bg-slate-300", "Offline"], ["bg-slate-100 border border-slate-200", "Status not known"], ["bg-indigo-400", "Recorded on site"]].map(([c, l]) => (
          <span key={l} className="inline-flex items-center gap-1.5"><span className={`h-3 w-5 rounded ${c}`} />{l}</span>
        ))}
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-1.5 rounded bg-rose-500" />Event (click to open)</span>
      </div>
      {cams.map((cam) => (
        <div key={cam.camera_id} className="space-y-1">
          <div className="flex items-center justify-between text-xs">
            <span className="font-bold text-slate-800">{cam.name}</span>
            <span className="text-slate-600">
              {cam.events.length} event{cam.events.length === 1 ? "" : "s"}
              {cam.recording?.status !== "reported" && " · recording not reported"}
            </span>
          </div>
          <div className="relative h-10 overflow-hidden rounded-lg bg-slate-50 ring-1 ring-slate-200" data-testid={`timeline-row-${cam.camera_id}`}>
            {cam.status_segments.map((s, i) => (
              <div key={`s${i}`} title={`${s.status}: ${new Date(s.start).toLocaleTimeString()}–${new Date(s.end).toLocaleTimeString()}`}
                className={`absolute top-0 h-6 ${STATUS_COLOURS[s.status] || STATUS_COLOURS.unknown}`}
                style={{ left: `${pos(s.start)}%`, width: `${Math.max(0.2, pos(s.end) - pos(s.start))}%` }} />
            ))}
            {(cam.recording?.ranges || []).map((r, i) => (
              <button key={`r${i}`} data-testid="recorded-range"
                aria-label={`Watch recording from ${new Date(r.start).toLocaleTimeString()} to ${new Date(r.end).toLocaleTimeString()}`}
                title="Watch the recording from here"
                onClick={(e) => {
                  const box = e.currentTarget.getBoundingClientRect();
                  const frac = box.width ? Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) : 0;
                  const a = new Date(r.start).getTime();
                  const b = new Date(r.end).getTime();
                  onWatch(cam, new Date(e.clientX ? a + frac * (b - a) : a));
                }}
                className="absolute bottom-0 h-3 bg-indigo-400 hover:bg-indigo-600 focus:bg-indigo-600 focus:outline-none"
                style={{ left: `${pos(r.start)}%`, width: `${Math.max(0.2, pos(r.end) - pos(r.start))}%` }} />
            ))}
            {cam.events.map((e) => (
              <button key={e.id} onClick={() => onOpen(e.id)}
                aria-label={`${e.label} at ${new Date(e.occurred_at).toLocaleTimeString()}`}
                title={`${e.label} at ${new Date(e.occurred_at).toLocaleTimeString()}`}
                className={`absolute top-0 h-8 w-1.5 -translate-x-1/2 rounded ${SEVERITY_COLOURS[e.severity] || "bg-slate-500"} hover:w-2.5 focus:w-2.5 focus:outline-none focus:ring-2 focus:ring-slate-900`}
                style={{ left: `${pos(e.occurred_at)}%` }} />
            ))}
          </div>
        </div>
      ))}
      <div className="relative h-4 text-xs text-slate-600" aria-hidden="true">
        {[0, 3, 6, 9, 12, 15, 18, 21, 24].map((h) => (
          <span key={h} className="absolute -translate-x-1/2" style={{ left: `${(h / 24) * 100}%` }}>{pad(h % 24)}:00</span>
        ))}
      </div>
      {query.data?.truncated && <p className="text-xs text-amber-700">Showing the first 5,000 events of this day.</p>}
    </div>
  );
}

function EventDetail({ evt, onClose, onRate, onCase }) {
  const assistant = useAssistant();
  const { t } = useLang();
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-sm" role="dialog"
      aria-modal="true" aria-label="Event details">
      <div className="max-h-[92vh] w-full max-w-2xl space-y-3 overflow-y-auto rounded-card bg-white p-4 shadow-float">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-slate-900">
            {evt.label || evt.type} · {evt.camera_name || `Camera ${evt.camera_id}`} ·{" "}
            <time dateTime={evt.occurred_at}>{when(evt.occurred_at)}</time>
          </h3>
          <button onClick={onClose} className="text-xs font-bold text-slate-600">Close</button>
        </div>
        {evt.clip_url ? (
          <ProtectedMedia video url={evt.clip_url} controls autoPlay muted downloadName={`event_${evt.id}`}
            className="aspect-video w-full rounded-card bg-black" />
        ) : evt.snapshot_url ? (
          <ProtectedMedia url={evt.snapshot_url} alt={evt.label || evt.type} className="w-full rounded-card" />
        ) : (
          <p className="text-sm text-slate-600">No snapshot or clip was saved for this event.</p>
        )}
        {evt.meta_json?.faces_blurred && <p className="text-xs text-slate-600">Faces blurred on the shop PC (best effort).</p>}
        {evt.meta_json?.test && <p className="text-xs font-bold text-sky-700">Test event, not a detection.</p>}
        {evt.meta_json?.clip_missing && <p className="text-xs text-amber-700">No clip: {evt.meta_json.clip_missing}.</p>}
        {evt.meta_json?.clip_dropped && <p className="text-xs text-amber-700">No clip: {evt.meta_json.clip_dropped}.</p>}
        <RateButtons evt={evt} onRate={onRate} />
        <div className="flex flex-wrap gap-2 border-t border-line pt-3">
          <button type="button" className="btn btn-sm btn-secondary"
            onClick={() => api.downloadBlob(`/events/${evt.id}/evidence-pack`, `evidence_event_${evt.id}.zip`)}>
            <Download aria-hidden="true" size={16} /> Download evidence (ZIP with checksums)
          </button>
          <button type="button" className="btn btn-sm btn-secondary" data-testid="explain-alert"
            onClick={() => assistant.open({ question: t("asst.explainQ"), eventId: evt.id })}>
            <MessageCircle aria-hidden="true" size={16} /> {t("asst.explain")}
          </button>
          {onCase && (
            <button type="button" className="btn btn-sm btn-secondary" onClick={() => onCase(evt)}>
              <FolderOpen aria-hidden="true" size={16} /> Open incident case
            </button>
          )}
        </div>
        <AlertsSent eventId={evt.id} />
      </div>
    </div>
  );
}

const DELIVERY_REASON = {
  cooldown: "held back: same camera alerted a moment ago (cool-down)",
  quiet_hours: "held back: quiet hours",
  below_channel_minimum: "held back: below this channel's minimum severity",
  already_sent_by_rule: "not repeated: another rule already sent it here",
  no_channel: "not sent: no alert channel is set up",
};
const CHANNEL_NAME = { telegram: "Telegram", email: "Email", web_push: "Browser" };

function AlertsSent({ eventId }) {
  const { data } = useQuery({ queryKey: ["eventDeliveries", eventId], queryFn: () => api.eventDeliveries(eventId),
    refetchInterval: (q) => (q.state.data?.deliveries || []).some((d) => d.status === "pending" || d.status === "sending") ? 2000 : false });
  const rows = data?.deliveries || [];
  return (
    <section aria-label="Alerts sent for this event" className="rounded-card border border-slate-200 p-3">
      <h4 className="text-xs font-bold text-slate-600">Alerts sent</h4>
      {rows.length === 0 ? (
        <p className="mt-1 text-sm text-slate-600">No alert rule matched this event.</p>
      ) : (
        <ul className="mt-1 space-y-1 text-sm" data-testid="alerts-sent">
          {rows.map((d) => (
            <li key={d.id} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-bold text-slate-800">{CHANNEL_NAME[d.channel_type] || "No channel"}</span>
              <span className="text-slate-600">rule “{d.rule_name || "deleted rule"}”</span>
              {d.status === "sent" && (
                <span className="text-emerald-700">
                  sent{d.latency_s != null ? ` ${d.latency_s.toFixed(1)} s after the event` : ""}
                  {d.error ? ` (${d.error})` : ""}
                </span>
              )}
              {(d.status === "pending" || d.status === "sending") && <span className="text-amber-700">sending…{d.attempts ? ` (try ${d.attempts + 1})` : ""}</span>}
              {d.status === "failed" && <span className="text-rose-700">failed: {d.error}</span>}
              {d.status === "suppressed" && <span className="text-slate-600">{DELIVERY_REASON[d.reason] || d.reason}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function FootagePlayer({ cam, at, onClose }) {
  const [state, setState] = useState({ phase: "asking", message: "", segments: [] });
  const [index, setIndex] = useState(0);
  const seekTo = React.useRef(null);

  React.useEffect(() => {
    let cancelled = false;
    const start = new Date(at.getTime() - 30e3);
    const end = new Date(at.getTime() + 90e3);
    (async () => {
      try {
        const cmd = await api.createAgentCommand(cam.edge_agent_id, "export_recording", {
          camera_id: cam.camera_id, start: start.toISOString(), end: end.toISOString(),
        });
        for (let i = 0; i < 60 && !cancelled; i += 1) {
          await new Promise((r) => setTimeout(r, 1500));
          const cur = await api.getAgentCommand(cam.edge_agent_id, cmd.id);
          if (cur.status === "done") {
            const segments = cur.result?.segments || [];
            if (!segments.length) throw new Error(cur.result?.fix || "No footage came back.");
            const first = segments.findIndex((s) => new Date(s.end) > at);
            const idx = first < 0 ? 0 : first;
            seekTo.current = Math.max(0, (at.getTime() - new Date(segments[idx].start).getTime()) / 1000);
            if (!cancelled) {
              setIndex(idx);
              setState({ phase: "ready", message: "", segments });
            }
            return;
          }
          if (cur.status === "failed" || cur.status === "expired") throw new Error(cur.result?.fix || "The CamTrack box could not send the footage.");
        }
        throw new Error("The CamTrack box did not answer in time.");
      } catch (err) {
        if (!cancelled) setState({ phase: "error", message: err.message, segments: [] });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [cam, at]);

  const seg = state.segments[index];
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-sm" role="dialog"
      aria-modal="true" aria-label="Recorded footage">
      <div className="w-full max-w-2xl space-y-3 rounded-card bg-white p-4 shadow-float">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-slate-900">
            {cam.name} · recording from {at.toLocaleTimeString()}
          </h3>
          <button onClick={onClose} className="text-xs font-bold text-slate-600">Close</button>
        </div>
        {state.phase === "asking" && <p className="text-sm text-slate-600" role="status">Asking the shop's CamTrack box for the footage…</p>}
        {state.phase === "error" && <p className="text-sm text-rose-700" role="alert">{state.message}</p>}
        {seg && (
          <div>
            <ProtectedMedia key={seg.url} video url={seg.url} controls autoPlay muted downloadName={`recording_${cam.camera_id}`}
              data-testid="footage-video"
              onLoadedMetadata={(e) => {
                if (seekTo.current != null) {
                  e.currentTarget.currentTime = seekTo.current; // start at the moment the owner clicked
                  seekTo.current = null;
                }
              }}
              onEnded={() => setIndex((i) => Math.min(state.segments.length - 1, i + 1))}
              className="aspect-video w-full rounded-card bg-black" />
            <p className="mt-2 text-xs text-slate-600">
              Part {index + 1} of {state.segments.length}: {new Date(seg.start).toLocaleTimeString()}–{new Date(seg.end).toLocaleTimeString()}.
              Recorded at 5 frames a second for review; your DVR keeps the full-quality copy.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
