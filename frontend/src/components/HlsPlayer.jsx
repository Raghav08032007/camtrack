import React, { useEffect, useRef, useState } from "react";
import Hls from "hls.js";

/**
 * Live HLS video player powered by hls.js (Apache-2.0),
 * with automatic fallback to periodic snapshot preview if HLS is not active.
 */
export default function HlsPlayer({ hlsUrl, snapshotUrl, token, cameraName }) {
  const videoRef = useRef(null);
  const [fallbackMode, setFallbackMode] = useState(!hlsUrl);

  useEffect(() => {
    if (!hlsUrl || !videoRef.current) {
      setFallbackMode(true);
      return;
    }

    const video = videoRef.current;
    let hls = null;

    if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = hlsUrl;
    } else if (Hls.isSupported()) {
      hls = new Hls({ lowLatencyMode: true, maxBufferLength: 6 });
      hls.loadSource(hlsUrl);
      hls.attachMedia(video);
      hls.on(Hls.Events.ERROR, (_evt, data) => {
        if (data.fatal) {
          setFallbackMode(true);
        }
      });
    } else {
      setFallbackMode(true);
    }

    return () => {
      if (hls) hls.destroy();
    };
  }, [hlsUrl]);

  if (fallbackMode && snapshotUrl) {
    return (
      <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-slate-950">
        <img
          src={`${snapshotUrl}?t=${Date.now()}`}
          alt={cameraName || "Camera snapshot"}
          className="h-56 w-full object-cover"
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
      <video ref={videoRef} autoPlay muted playsInline controls className="h-56 w-full object-cover" />
      <span className="absolute top-2 left-2 rounded-full bg-emerald-600/90 px-2.5 py-0.5 text-[10px] font-bold text-white">
        LIVE HLS
      </span>
    </div>
  );
}
