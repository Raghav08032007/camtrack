import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";

/**
 * How long recordings are kept and how much of the shop PC's disk they may use. The CamTrack box applies it:
 * older footage is deleted first, and recording pauses before the disk fills up.
 */
export default function RecordingSettings() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["retentionPolicy"], queryFn: api.getRetention });
  const [days, setDays] = useState("");
  const [gb, setGb] = useState("");
  const [msg, setMsg] = useState({ ok: true, text: "" });
  const [loaded, setLoaded] = useState(false);

  // Fill the form from the server once. A later refetch (window focus, after saving) must not overwrite what the
  // owner is typing; measured in Phase 8, a late first load replaced typed values with the saved defaults.
  useEffect(() => {
    if (data && !loaded) {
      setDays(String(data.retention_days));
      setGb(String(data.max_storage_gb));
      setLoaded(true);
    }
  }, [data, loaded]);

  const save = useMutation({
    mutationFn: () => api.setRetention({ retention_days: Number(days), max_storage_gb: Number(gb) }),
    onSuccess: (res) => {
      setMsg({ ok: true, text: `Saved. Recordings are kept ${res.retention_days} days and use at most ${res.max_storage_gb} GB on the shop PC.` });
      qc.invalidateQueries({ queryKey: ["retentionPolicy"] });
    },
    onError: (err) => setMsg({ ok: false, text: err.message }),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setMsg({ ok: true, text: "" });
        save.mutate();
      }}
      className="space-y-4 rounded-card border border-slate-200 p-6"
      aria-labelledby="rec-settings-title"
    >
      <div>
        <h2 id="rec-settings-title" className="text-xl font-bold text-slate-900">Recordings</h2>
        <p className="mt-1 text-sm text-slate-600">
          Cameras you set to <span className="font-bold">Record</span> (on the Sites &amp; cameras page) are recorded on the shop's
          CamTrack PC. Footage stays in the shop. The oldest footage is deleted first when it is older than the days below or
          when recordings reach the size limit. Recording pauses if the PC has less than 5 GB free.
        </p>
      </div>
      <fieldset disabled={!loaded} className="grid gap-4 sm:grid-cols-2">
        <label htmlFor="rec-days" className="flex flex-col gap-1 text-xs font-bold text-slate-700">
          Keep recordings for (days)
          <input id="rec-days" type="number" min="1" max="365" step="1" required value={days}
            onChange={(e) => setDays(e.target.value)}
            className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-normal" />
        </label>
        <label htmlFor="rec-gb" className="flex flex-col gap-1 text-xs font-bold text-slate-700">
          Use at most (GB of the shop PC's disk)
          <input id="rec-gb" type="number" min="0.1" max="10000" step="0.1" required value={gb}
            onChange={(e) => setGb(e.target.value)}
            className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-normal" />
        </label>
      </fieldset>
      <p className="text-xs text-slate-600">
        For a rough idea: on our small test video (640×360, little movement) one camera used about 0.45 GB a day.
        Real cameras send larger, busier pictures (up to 960 px wide here) and will use more; we have not measured one
        yet. Your DVR keeps its own full-quality copy.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={save.isPending || !loaded}
          className="rounded-control bg-slate-900 px-4 py-2 text-xs font-bold text-white disabled:opacity-60">
          {save.isPending ? "Saving…" : "Save"}
        </button>
        {msg.text && (
          <span role={msg.ok ? "status" : "alert"} className={`text-xs font-bold ${msg.ok ? "text-emerald-700" : "text-rose-700"}`}>
            {msg.text}
          </span>
        )}
      </div>
    </form>
  );
}
