import React, { useState } from "react";
import { discoverOnvif, runAlprOcr } from "../api.js";

export default function VisionTools() {
  const [sampleText, setSampleText] = useState("KA 01 AB 1234");
  const [alprResult, setAlprResult] = useState(null);
  const [alprLoading, setAlprLoading] = useState(false);

  const [onvifResult, setOnvifResult] = useState(null);
  const [onvifLoading, setOnvifLoading] = useState(false);

  async function handleSampleAlpr() {
    setAlprLoading(true);
    try {
      const res = await runAlprOcr({ sample_text: sampleText });
      setAlprResult(res);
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
        const res = await runAlprOcr({ image_b64: reader.result });
        setAlprResult(res);
      } finally {
        setAlprLoading(false);
      }
    };
    reader.readAsDataURL(file);
  }

  async function handleOnvifScan() {
    setOnvifLoading(true);
    try {
      const res = await discoverOnvif(1.5);
      setOnvifResult(res);
    } finally {
      setOnvifLoading(false);
    }
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-900">
          Vision Tools · ALPR, OCR &amp; ONVIF LAN Discovery
        </h2>
        <p className="text-sm text-slate-500">
          Test local open-source plate/signage localization and LAN ONVIF camera discovery with zero cloud uploads.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* ALPR / Signage Analyzer */}
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <div>
            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
              fast-alpr / OpenCV
            </span>
            <h3 className="mt-2 text-lg font-extrabold text-slate-900">License Plate &amp; Signage Locator</h3>
            <p className="text-xs text-slate-500">
              Upload a vehicle/gate photo or test with a synthetic Indian license plate.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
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
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-bold text-white shadow-md"
            >
              {alprLoading ? "Scanning..." : "Test Sample Plate"}
            </button>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-600">Or upload your own image:</label>
            <input
              type="file"
              accept="image/*"
              onChange={handleFileUpload}
              className="mt-1 block w-full text-xs text-slate-500 file:mr-3 file:rounded-xl file:border-0 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-xs file:font-bold file:text-indigo-700"
            />
          </div>

          {alprResult && (
            <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 p-3">
              <div className="flex items-center justify-between text-xs font-bold text-slate-700">
                <span>Engine: {alprResult.engine}</span>
                <span className="text-emerald-700">{alprResult.candidates_found} region(s) found</span>
              </div>
              {alprResult.annotated_b64 && (
                <img
                  src={`data:image/jpeg;base64,${alprResult.annotated_b64}`}
                  alt="ALPR Result"
                  className="w-full rounded-xl border border-slate-200"
                />
              )}
              {alprResult.plate_crop_b64 && (
                <div className="flex items-center gap-3">
                  <span className="text-xs font-bold text-slate-600">Top Crop:</span>
                  <img
                    src={`data:image/jpeg;base64,${alprResult.plate_crop_b64}`}
                    alt="Plate Crop"
                    className="h-12 rounded-lg border border-emerald-300"
                  />
                </div>
              )}
            </div>
          )}
        </div>

        {/* ONVIF LAN Discovery */}
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <div>
            <span className="rounded-full bg-sky-50 px-2.5 py-0.5 text-[11px] font-bold text-sky-700">
              python-onvif-zeep · WS-Discovery
            </span>
            <h3 className="mt-2 text-lg font-extrabold text-slate-900">ONVIF LAN Camera Discovery</h3>
            <p className="text-xs text-slate-500">
              Sends a local UDP multicast WS-Discovery probe (239.255.255.250:3702) to find IP cameras on your Wi-Fi/LAN.
            </p>
          </div>

          <button
            type="button"
            onClick={handleOnvifScan}
            disabled={onvifLoading}
            className="btn-3d rounded-xl bg-gradient-to-r from-sky-500 to-indigo-600 px-5 py-2.5 text-xs font-bold text-white shadow-md"
          >
            {onvifLoading ? "Probing LAN..." : "Scan Local Network (ONVIF)"}
          </button>

          {onvifResult && (
            <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs">
              <p className="font-bold text-slate-700">
                Probe sent (timeout {onvifResult.timeout_seconds}s) · Found {onvifResult.discovered.length} device(s)
              </p>
              {onvifResult.discovered.length === 0 ? (
                <p className="mt-1 text-slate-500">
                  No ONVIF cameras responded on this subnet. Ensure cameras and this PC are on the same LAN with ONVIF
                  enabled.
                </p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {onvifResult.discovered.map((d, idx) => (
                    <li key={idx} className="rounded-lg bg-white p-2 font-mono text-slate-700">
                      {d.ip} — {d.xaddrs.join(", ")}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
