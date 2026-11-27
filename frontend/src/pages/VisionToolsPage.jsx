import React, { useState } from "react";
import { api } from "../api.js";

export default function VisionToolsPage() {
  const [sampleText, setSampleText] = useState("KA 01 AB 1234");
  const [alprResult, setAlprResult] = useState(null);
  const [alprLoading, setAlprLoading] = useState(false);
  const [onvifResult, setOnvifResult] = useState(null);
  const [onvifLoading, setOnvifLoading] = useState(false);

  async function handleSampleAlpr() {
    setAlprLoading(true);
    try {
      setAlprResult(await api.alprOcr({ sample_text: sampleText }));
    } finally {
      setAlprLoading(false);
    }
  }

  function handleFileUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      setAlprLoading(true);
      try {
        setAlprResult(await api.alprOcr({ image_b64: reader.result }));
      } finally {
        setAlprLoading(false);
      }
    };
    reader.readAsDataURL(file);
  }

  async function handleOnvifScan() {
    setOnvifLoading(true);
    try {
      setOnvifResult(await api.onvifDiscover(1.5));
    } finally {
      setOnvifLoading(false);
    }
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-900">
          Vision Tools · Warehouse ALPR &amp; ONVIF LAN Discovery
        </h2>
        <p className="text-sm text-slate-500">
          Test local open-source plate/signage localization and LAN ONVIF camera discovery.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <h3 className="text-lg font-extrabold text-slate-900">License Plate &amp; Signage Locator</h3>
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              value={sampleText}
              onChange={(e) => setSampleText(e.target.value)}
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs"
            />
            <button
              type="button"
              onClick={handleSampleAlpr}
              disabled={alprLoading}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-bold text-white"
            >
              {alprLoading ? "Scanning..." : "Test Sample Plate"}
            </button>
          </div>
          <input
            type="file"
            accept="image/*"
            onChange={handleFileUpload}
            className="block w-full text-xs text-slate-500 file:mr-3 file:rounded-xl file:border-0 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-xs file:font-bold file:text-indigo-700"
          />
          {alprResult && (
            <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <p className="font-bold text-emerald-700">
                {alprResult.engine} · {alprResult.candidates_found} region(s) found
              </p>
              {alprResult.annotated_b64 && (
                <img
                  src={`data:image/jpeg;base64,${alprResult.annotated_b64}`}
                  alt="ALPR"
                  className="w-full rounded-xl"
                />
              )}
            </div>
          )}
        </div>

        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <h3 className="text-lg font-extrabold text-slate-900">ONVIF LAN Camera Discovery</h3>
          <p className="text-xs text-slate-500">
            Sends a local UDP WS-Discovery probe (239.255.255.250:3702) to find IP cameras on your LAN.
          </p>
          <button
            type="button"
            onClick={handleOnvifScan}
            disabled={onvifLoading}
            className="btn-3d rounded-xl bg-gradient-to-r from-sky-500 to-indigo-600 px-5 py-2.5 text-xs font-bold text-white"
          >
            {onvifLoading ? "Probing LAN..." : "Scan Local Network (ONVIF)"}
          </button>
          {onvifResult && (
            <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs">
              <p className="font-bold text-slate-700">
                Found {onvifResult.discovered.length} device(s)
              </p>
              {onvifResult.discovered.map((d, i) => (
                <p key={i} className="mt-1 font-mono text-slate-600">
                  {d.ip} — {d.xaddrs.join(", ")}
                </p>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
