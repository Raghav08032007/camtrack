import React, { useEffect, useState } from "react";
import { getToken } from "../api.js";

/**
 * Fetch a tenant-only snapshot or clip with the login token and show it.
 * A clip the browser cannot play says so and offers a download, instead of a silent black box.
 */
export default function ProtectedMedia({ url, video = false, downloadName = "clip", ...props }) {
  const [src, setSrc] = useState("");
  const [type, setType] = useState("");
  const [failed, setFailed] = useState(false);
  const [unplayable, setUnplayable] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = "";
    setSrc("");
    setFailed(false);
    setUnplayable(false);
    fetch(url, { headers: { Authorization: `Bearer ${getToken()}` }, signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw new Error("Media unavailable");
        return r.blob();
      })
      .then((blob) => {
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob);
          setType(blob.type || "");
          setSrc(objectUrl);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  if (!src) return <div className="p-4 text-xs text-slate-600">{failed ? "Media unavailable" : "Loading media…"}</div>;
  if (!video) return <img src={src} {...props} />;
  if (unplayable) {
    // stored files may end in .enc (encrypted at rest); the server sends the real type
    const ext = type.includes("webm") || url.toLowerCase().replace(/\.enc$/, "").endsWith(".webm") ? ".webm" : ".mp4";
    return (
      <div role="alert" className="rounded-card bg-slate-900 p-6 text-center text-sm text-slate-200">
        This browser cannot play this clip.{" "}
        <a href={src} download={`${downloadName}${ext}`} className="font-bold text-emerald-300 underline">
          Download it
        </a>{" "}
        to watch it in another player.
      </div>
    );
  }
  return <video src={src} onError={() => setUnplayable(true)} data-testid="event-clip" {...props} />;
}
