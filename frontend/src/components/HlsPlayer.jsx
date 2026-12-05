import React, { useEffect, useRef, useState } from "react";

/**
 * Live camera player: uses MJPEG direct stream when HLS (MediaMTX) is offline
 * and lazy-loads hls.js only when HLS playback is active.
 */
export default function HlsPlayer({ hlsUrl, mjpegUrl, snapshotUrl, token, cameraName }) {
  const videoRef = useRef(null);
  const [useMjpeg, setUseMjpeg] = useState(Boolean(mjpegUrl) || !hlsUrl);

  useEffect(() => {
    if (useMjpeg || !hlsUrl || !videoRef.current) {
      return;
    }

    const video = videoRef.current;
    let hls = null;
    let cancelled = false;

    if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = hlsUrl;
    } else {
      import("hls.js").then(({ default: Hls }) => {
        if (cancelled) return;
        if (Hls.isSupported()) {
          hls = new Hls({ lowLatencyMode: true, maxBufferLength: 6, manifestLoadingMaxRetry: 0 });
          hls.loadSource(hlsUrl);
          hls.attachMedia(video);
          hls.on(Hls.Events.ERROR, (_evt, data) => {
            if (data.fatal) {
              setUseMjpeg(true);
            }
          });
        } else {
          setUseMjpeg(true);
        }
      });
    }

    return () => {
      cancelled = true;
      if (hls) hls.destroy();
    };
  }, [hlsUrl, useMjpeg]);

  if (useMjpeg && mjpegUrl && token) {
    const streamSrc = `/api${mjpegUrl.replace(/^\/api/, "")}?token=${encodeURIComponent(token)}`;
    return (
      <div className="relative overflow-hidden rounded-2xl border border-emerald-200 bg-slate-950">
        <img
          src={streamSrc}
          alt={cameraName || "Live camera stream"}
          className="max-h-[420px] w-full object-contain bg-black"
        />
        <span className="absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full bg-emerald-600/90 px-3 py-1 text-[11px] font-extrabold text-white shadow">
          <span className="h-2 w-2 animate-pulse rounded-full bg-white" />
          LIVE VIDEO (DIRECT STREAM)
        </span>
      </div>
    );
  }

  if (useMjpeg && snapshotUrl) {
    return (
      <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-slate-950">
        <img
          src={`${snapshotUrl}?t=${Date.now()}`}
          alt={cameraName || "Camera snapshot"}
          className="h-64 w-full object-cover"
          onError={(e) => {
            e.currentTarget.style.display = "none";
          }}
        />
        <span className="absolute bottom-2 right-2 rounded-full bg-slate-900/80 px-2.5 py-1 text-[10px] font-bold text-slate-200">
          Snapshot Preview (HLS offline)
        </span>
      </div>
    );
  }

  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-black">
      <video ref={videoRef} controls autoPlay muted playsInline className="h-64 w-full object-contain" />
      <span className="absolute left-2 top-2 rounded-full bg-emerald-600/90 px-2.5 py-0.5 text-[10px] font-bold text-white">
        LIVE HLS · {cameraName}
      </span>
    </div>
  );
}
