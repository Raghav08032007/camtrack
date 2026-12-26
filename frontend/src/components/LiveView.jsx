import React, { useEffect, useRef, useState } from "react";
import { getToken } from "../api.js";

/**
 * Live view: asks the server for the newest frame of a camera a few times a second, with the normal
 * login header (no token in a URL). Shows how old the picture is, and says plainly when there is none.
 */
// Data saver (Phase 11): a 480-pixel, lower-quality picture about once a second instead of four, for mobile data.
const SAVER_POLL_MS = 1000;

export default function LiveView({ cameraId, cameraName, saver = false }) {
  const [src, setSrc] = useState("");
  const [state, setState] = useState({ phase: "connecting", message: "", ageMs: null, source: "", faceBlur: null });
  const [attempt, setAttempt] = useState(0);
  const lastFrameAt = useRef(0);
  const [, setTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const auth = { Authorization: `Bearer ${getToken()}` };
    let objectUrl = "";
    let seq = 0;
    let stopped = false;
    setSrc("");
    setState({ phase: "connecting", message: "", ageMs: null, source: "", faceBlur: null });

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    async function run() {
      const start = await fetch(`/api/cameras/${cameraId}/live/start`, { method: "POST", headers: auth, signal: controller.signal });
      const info = await start.json().catch(() => ({}));
      if (!start.ok) {
        setState((s) => ({ ...s, phase: "unavailable", message: info.error || "Live view is not available." }));
        return;
      }
      setState((s) => ({ ...s, faceBlur: info.face_blur }));
      let failures = 0;
      while (!stopped) {
        try {
          const size = saver ? "&size=small" : "";
          const r = await fetch(`/api/cameras/${cameraId}/live/frame?after=${seq}&wait=2${size}`, { headers: auth, signal: controller.signal });
          if (r.status === 204) continue; // nothing newer yet
          if (!r.ok) {
            const body = await r.json().catch(() => ({}));
            setState((s) => ({ ...s, phase: "error", message: body.error || "The camera stopped sending pictures." }));
            return;
          }
          seq = Number(r.headers.get("X-Frame-Seq") || seq + 1);
          const ageMs = Number(r.headers.get("X-Frame-Age-Ms") || 0);
          const blob = await r.blob();
          const next = URL.createObjectURL(blob);
          if (objectUrl) URL.revokeObjectURL(objectUrl);
          objectUrl = next;
          lastFrameAt.current = Date.now();
          failures = 0;
          setSrc(next);
          setState((s) => ({ ...s, phase: "live", ageMs, source: r.headers.get("X-Frame-Source") || "" }));
          await sleep(saver ? SAVER_POLL_MS : (info.poll_ms || 250));
        } catch (err) {
          if (controller.signal.aborted) return;
          failures += 1;
          await sleep(Math.min(5000, 500 * failures));
        }
      }
    }
    run().catch(() => {
      if (!controller.signal.aborted) setState((s) => ({ ...s, phase: "error", message: "Could not reach the server." }));
    });
    const timer = setInterval(() => setTick((t) => t + 1), 1000);
    return () => {
      stopped = true;
      controller.abort();
      clearInterval(timer);
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [cameraId, attempt, saver]);

  const stale = state.phase === "live" && Date.now() - lastFrameAt.current > 5000;
  const staleFor = Math.round((Date.now() - lastFrameAt.current) / 1000);
  return (
    <div className="relative overflow-hidden bg-ink" data-testid="live-view"
      data-source={state.source} data-saver={saver ? "on" : "off"}>
      {src ? (
        <img src={src} alt={`Live view of ${cameraName || "camera"}`} className="max-h-[420px] w-full bg-black object-contain"
          data-testid="live-frame" />
      ) : (
        <div className="flex aspect-video items-center justify-center p-6 text-center text-sm text-white/80">
          {state.phase === "connecting" ? "Connecting to the camera…" : state.message}
        </div>
      )}
      {state.phase === "live" && (
        <span role="status" data-testid="live-badge"
          className={`absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold text-white ${stale ? "bg-warn" : "bg-ok"}`}>
          <span className={`h-2 w-2 rounded-full bg-white ${stale ? "" : "animate-pulse"}`} />
          {stale ? `NO NEW PICTURE FOR ${staleFor} S` : "LIVE"}
          {/* The lag changes with every frame; keep it out of the live region so screen readers are not interrupted. */}
          {!stale && state.ageMs > 1500 && <span aria-hidden="true">{` · ${(state.ageMs / 1000).toFixed(1)} s behind`}</span>}
        </span>
      )}
      {state.faceBlur && state.phase === "live" && (
        <span className="absolute right-3 top-3 rounded-full bg-ink/80 px-3 py-1 text-xs font-semibold text-white">Faces blurred</span>
      )}
      {(state.phase === "error" || state.phase === "unavailable") && (
        <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-3 bg-ink/90 px-4 py-2 text-sm text-white" role="alert">
          <span>{state.message}</span>
          <button onClick={() => setAttempt((a) => a + 1)} className="btn btn-sm bg-white text-ink">Try again</button>
        </div>
      )}
    </div>
  );
}
