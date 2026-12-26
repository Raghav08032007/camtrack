// Phase 7: a rule the assistant drafted from the owner's words. Nothing is saved until the owner presses Save;
// every save can be undone. A missing zone is drawn here on the camera's picture before saving.
import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Undo2 } from "lucide-react";
import { api, getToken } from "../api.js";
import { useLang } from "../i18n/index.jsx";

const WHOLE = [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }];

export default function RuleDraftCard({ draft, requestText, onPick, onLink }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const [state, setState] = useState("open"); // open | saving | saved | undoing | undone | cancelled
  const [error, setError] = useState("");
  const [changeIds, setChangeIds] = useState([]);
  const [points, setPoints] = useState([]);
  const starter = draft.warnings?.find((w) => w.code === "starter_overlap");
  const quiet = draft.warnings?.find((w) => w.code === "quiet_hours");
  const [disableStarter, setDisableStarter] = useState(false);
  const [sendQuiet, setSendQuiet] = useState(false);
  const zone = draft.zone_needed;

  const refresh = () => ["alertRules", "alertRuleStats", "ruleChanges", "ruleOrganize", "ruleBaselines"]
    .forEach((k) => qc.invalidateQueries({ queryKey: [k] }));

  async function save() {
    if (zone && points.length < 3) { setError(t("asst.draft.zoneFirst")); return; }
    setState("saving");
    setError("");
    const body = { action: draft.action, request_text: requestText,
      disable_rule_ids: disableStarter && starter ? [starter.rule_id] : [] };
    if (draft.action === "create") {
      body.rule = { ...draft.rule, send_in_quiet_hours: draft.rule.send_in_quiet_hours || sendQuiet };
      if (zone) body.zone = { camera_id: zone.camera_id, type: zone.type, name: zone.name, polygon: points };
    } else {
      body.target_id = draft.target.id;
      if (draft.action === "update") body.changes = draft.changes;
    }
    try {
      const res = await api.assistantConfirmRule(body);
      setChangeIds(res.change_ids || []);
      setState("saved");
      refresh();
    } catch (e) {
      setError(e.message);
      setState("open");
    }
  }

  async function undo() {
    setState("undoing");
    setError("");
    try {
      for (const id of [...changeIds].reverse()) await api.undoRuleChange(id);
      setState("undone");
      refresh();
    } catch (e) {
      setError(e.message);
      setState("saved");
    }
  }

  if (draft.action === "clarify") {
    return (
      <div className="space-y-2 rounded-card border border-line bg-surface p-3 text-sm" data-testid="rule-draft">
        <p className="text-ink">{draft.summary?.[0]}</p>
        {draft.missing === "opening_hours" && (
          <Link to="/settings" onClick={onLink} className="font-medium text-brand underline underline-offset-2">{t("asst.draft.setHours")}</Link>
        )}
        {draft.choices?.length > 0 && (
          <div className="flex flex-wrap gap-2" role="group"
            aria-label={t(draft.missing === "rule" ? "asst.draft.pickRule" : draft.missing === "kind" ? "asst.draft.pickKind" : "asst.draft.pickCamera")}>
            {draft.choices.map((c) => (
              <button key={c.id} type="button" className="btn btn-sm btn-secondary"
                onClick={() => onPick(draft.missing === "kind" ? `${requestText} (watch: ${c.id})`
                  : `${requestText} (${draft.missing === "rule" ? "rule" : "camera"}: ${c.name})`)}>
                {c.name}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }
  if (draft.action === "refuse") return null; // the answer text says why

  const isDelete = draft.action === "delete";
  const done = state === "saved" || state === "undoing";
  return (
    <div className="space-y-3 rounded-card border border-brand/40 bg-surface p-3 text-sm" data-testid="rule-draft">
      <ul className="space-y-1 text-ink" data-testid="rule-draft-summary">
        {draft.rule?.name && <li className="font-semibold">{draft.rule.name}</li>}
        {draft.summary.map((line, i) => <li key={i}>{line}</li>)}
      </ul>
      {draft.assumptions?.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-ink-soft">{t("asst.draft.assumed")}</p>
          <ul className="list-disc pl-4 text-xs text-ink-soft">{draft.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
        </div>
      )}
      {draft.warnings?.filter((w) => w.code !== "zone_needed").length > 0 && (
        <ul className="space-y-1" data-testid="rule-draft-warnings">
          {draft.warnings.filter((w) => w.code !== "zone_needed").map((w, i) => (
            <li key={i} className="flex gap-2 rounded-control bg-warn-soft px-2 py-1.5 text-xs text-ink">
              <AlertTriangle aria-hidden="true" size={14} className="mt-0.5 shrink-0 text-warn" />
              <span>{w.text}</span>
            </li>
          ))}
        </ul>
      )}
      {zone && state === "open" && (
        <ZoneSketch cameraId={zone.camera_id} label={t("asst.draft.drawZone", { type: zone.type, camera: zone.camera })}
          points={points} setPoints={setPoints} />
      )}
      {state === "open" && (starter || quiet) && (
        <div className="space-y-1">
          {starter && (
            <label className="flex min-h-touch items-center gap-2 text-sm text-ink">
              <input type="checkbox" checked={disableStarter} onChange={(e) => setDisableStarter(e.target.checked)} className="h-5 w-5" />
              {t("asst.draft.disableStarter")}
            </label>
          )}
          {quiet && (
            <label className="flex min-h-touch items-center gap-2 text-sm text-ink">
              <input type="checkbox" checked={sendQuiet} onChange={(e) => setSendQuiet(e.target.checked)} className="h-5 w-5" />
              {t("asst.draft.sendQuiet")}
            </label>
          )}
        </div>
      )}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {(state === "open" || state === "saving") && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className={`btn btn-sm ${isDelete ? "btn-danger" : "btn-primary"}`} onClick={save}
            disabled={state === "saving"} data-testid="rule-draft-save">
            {state === "saving" ? t("asst.draft.saving") : isDelete ? t("asst.draft.delete") : t("asst.draft.save")}
          </button>
          <button type="button" className="btn btn-sm btn-secondary" onClick={() => setState("cancelled")}
            disabled={state === "saving"}>{t("asst.draft.cancel")}</button>
        </div>
      )}
      {state === "cancelled" && <p className="text-xs text-ink-muted" role="status">{t("asst.draft.cancelled")}</p>}
      {done && (
        <div className="flex flex-wrap items-center gap-3" role="status">
          <span className="inline-flex items-center gap-1 font-medium text-ok"><Check aria-hidden="true" size={16} />{t("asst.draft.saved")}</span>
          <button type="button" className="btn btn-sm btn-secondary" onClick={undo} disabled={state === "undoing"}
            data-testid="rule-draft-undo">
            <Undo2 aria-hidden="true" size={14} /> {t("asst.draft.undo")}
          </button>
          <Link to="/rules" onClick={onLink} className="text-xs font-medium text-brand underline underline-offset-2">{t("asst.draft.openRules")}</Link>
        </div>
      )}
      {state === "undone" && <p className="text-xs text-ink-muted" role="status">{t("asst.draft.undone")}</p>}
    </div>
  );
}

// Draw the missing zone on the camera's picture: tap to add corners. Keyboard users can use the whole picture.
function ZoneSketch({ cameraId, label, points, setPoints }) {
  const { t } = useLang();
  const boxRef = useRef(null);
  const [img, setImg] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const ctl = new AbortController();
    let url = "";
    setImg("");
    setFailed(false);
    fetch(api.cameraSnapshotUrl(cameraId), { headers: { Authorization: `Bearer ${getToken()}` }, signal: ctl.signal })
      .then((r) => { if (!r.ok) throw new Error("no picture"); return r.blob(); })
      .then((b) => { url = URL.createObjectURL(b); setImg(url); })
      .catch(() => { if (!ctl.signal.aborted) setFailed(true); });
    return () => { ctl.abort(); if (url) URL.revokeObjectURL(url); };
  }, [cameraId]);
  function add(e) {
    const r = boxRef.current.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    setPoints((p) => [...p, { x: +x.toFixed(4), y: +y.toFixed(4) }]);
  }
  const path = points.map((p) => `${p.x * 100},${p.y * 100}`).join(" ");
  return (
    <div className="space-y-2" data-testid="zone-sketch">
      <p className="text-xs font-semibold text-ink">{label}</p>
      <div ref={boxRef} className="relative aspect-video w-full cursor-crosshair overflow-hidden rounded-control bg-ink"
        onClick={add} data-testid="zone-sketch-area">
        {img && <img src={img} alt="" className="h-full w-full object-cover" />}
        {!img && (
          <p className="absolute inset-x-0 top-2 px-3 text-center text-xs text-white">
            {failed ? t("asst.draft.noPicture") : t("asst.draft.loadingPicture")}
          </p>
        )}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
          {points.length >= 3 && <polygon points={path} fill="rgba(37,99,235,0.3)" stroke="#1d4ed8" strokeWidth="0.6" />}
          {points.length > 0 && points.length < 3 && <polyline points={path} fill="none" stroke="#1d4ed8" strokeWidth="0.6" />}
          {points.map((p, i) => <circle key={i} cx={p.x * 100} cy={p.y * 100} r="1.2" fill="#1d4ed8" />)}
        </svg>
      </div>
      <p className="text-xs text-ink-muted" aria-live="polite">{t("asst.draft.points", { n: points.length })}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-sm btn-secondary" onClick={() => setPoints(WHOLE)}>{t("asst.draft.wholePicture")}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPoints((p) => p.slice(0, -1))} disabled={!points.length}>
          {t("asst.draft.undoPoint")}
        </button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPoints([])} disabled={!points.length}>{t("asst.draft.clear")}</button>
      </div>
    </div>
  );
}
