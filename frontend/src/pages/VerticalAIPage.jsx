import React, { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { api } from "../api.js";

const VERTICALS = ["retail", "restaurant", "industrial", "services", "farming"];
const VERTICAL_META = {
  retail:      { icon: "🛒", color: "from-pink-500 to-rose-600",    label: "Retail"      },
  restaurant:  { icon: "🍽️", color: "from-orange-500 to-amber-600", label: "Restaurant"  },
  industrial:  { icon: "🏭", color: "from-slate-600 to-zinc-700",   label: "Industrial"  },
  services:    { icon: "🏥", color: "from-cyan-500 to-blue-600",    label: "Services"    },
  farming:     { icon: "🌾", color: "from-green-500 to-emerald-700",label: "Farming"     },
};

function Badge({ text, variant = "info" }) {
  const colors = {
    info:     "bg-indigo-100 text-indigo-700",
    warning:  "bg-amber-100 text-amber-700",
    critical: "bg-red-100 text-red-700",
    success:  "bg-green-100 text-green-700",
  };
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${colors[variant]}`}>
      {text}
    </span>
  );
}

function VerticalCard({ vertical, model, onTrain, onInfer, training, inferring }) {
  const meta = VERTICAL_META[vertical];
  return (
    <div className="rounded-2xl border border-white/60 bg-white/80 shadow-lg shadow-indigo-100 overflow-hidden backdrop-blur">
      {/* Header */}
      <div className={`bg-gradient-to-r ${meta.color} p-4 text-white`}>
        <div className="flex items-center gap-3">
          <span className="text-3xl">{meta.icon}</span>
          <div>
            <h3 className="text-lg font-bold">{meta.label} Vertical AI</h3>
            <p className="text-xs opacity-80">
              {model?.status === "custom_trained"
                ? `✅ Custom model · mAP@50: ${(model.final_mAP50 * 100).toFixed(1)}%`
                : "⚡ COCO-80 fallback — train custom model"}
            </p>
          </div>
        </div>
      </div>

      {/* Classes */}
      <div className="p-4">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Detection Classes</p>
        <div className="flex flex-wrap gap-1.5">
          {(model?.class_names || []).slice(0, 8).map((cls) => (
            <Badge key={cls} text={cls.replace(/_/g, " ")} variant="info" />
          ))}
          {(model?.class_names || []).length > 8 && (
            <Badge text={`+${(model?.class_names || []).length - 8} more`} variant="info" />
          )}
        </div>

        {/* Model Status */}
        <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <Stat label="Model Status" value={model?.status === "custom_trained" ? "Custom Trained" : "COCO Fallback"} />
          <Stat label="Classes" value={model?.class_names?.length ?? "—"} />
          {model?.inference_ms_cpu && <Stat label="CPU Latency" value={`${model.inference_ms_cpu} ms`} />}
          {model?.inference_ms_gpu && <Stat label="GPU Latency" value={`${model.inference_ms_gpu} ms`} />}
        </div>

        {/* Actions */}
        <div className="mt-4 flex gap-2">
          <button
            onClick={() => onTrain(vertical)}
            disabled={training}
            className="flex-1 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 py-2 text-xs font-bold text-white shadow hover:opacity-90 disabled:opacity-50 transition"
          >
            {training ? "Training…" : "🚀 Train Model"}
          </button>
          <button
            onClick={() => onInfer(vertical)}
            disabled={inferring}
            className="flex-1 rounded-xl bg-gradient-to-r from-cyan-500 to-teal-600 py-2 text-xs font-bold text-white shadow hover:opacity-90 disabled:opacity-50 transition"
          >
            {inferring ? "Running…" : "🔍 Test Inference"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="rounded-xl bg-slate-50 p-2.5 text-center">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{label}</p>
      <p className="mt-0.5 text-sm font-bold text-slate-800">{value}</p>
    </div>
  );
}

function PricingTierCard({ tier }) {
  const colors = {
    freemium:     "from-slate-100 to-slate-200 border-slate-300",
    starter:      "from-blue-50 to-indigo-100 border-indigo-300",
    professional: "from-violet-50 to-purple-100 border-purple-400",
    enterprise:   "from-amber-50 to-yellow-100 border-yellow-500",
  };
  const color = colors[tier.tier_key] || "from-slate-50 to-slate-100 border-slate-200";
  return (
    <div className={`rounded-2xl border bg-gradient-to-br ${color} p-5 shadow`}>
      <h4 className="mb-1 text-base font-extrabold text-slate-800">{tier.name}</h4>
      <p className="mb-3 text-2xl font-black text-indigo-700">
        {tier.price_inr_per_month === 0 && tier.tier_key === "enterprise"
          ? "Custom"
          : tier.price_inr_per_month === 0
          ? "Free"
          : `₹${tier.price_inr_per_month.toLocaleString()}/mo`}
        {tier.price_usd_per_month > 0 && (
          <span className="ml-2 text-sm font-semibold text-slate-500">(${tier.price_usd_per_month})</span>
        )}
      </p>
      <p className="mb-2 text-xs font-semibold text-slate-500">
        {typeof tier.cameras === "number" ? `${tier.cameras} cameras` : "Unlimited cameras"} ·{" "}
        {tier.storage_days} days storage
      </p>
      <ul className="space-y-1">
        {tier.features.slice(0, 5).map((f, i) => (
          <li key={i} className="flex items-start gap-1.5 text-xs text-slate-700">
            <span className="mt-0.5 text-green-500">✓</span> {f}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function VerticalAIPage() {
  const [trainingVertical, setTrainingVertical] = useState(null);
  const [inferringVertical, setInferringVertical] = useState(null);
  const [trainingResult, setTrainingResult] = useState(null);
  const [inferResult, setInferResult] = useState(null);
  const [activeTab, setActiveTab] = useState("models");

  const { data: modelsData, refetch: refetchModels } = useQuery({
    queryKey: ["vertical-models"],
    queryFn: () => api.verticalModels(),
  });

  const { data: tiersData } = useQuery({
    queryKey: ["market-tiers"],
    queryFn: () => api.marketTiers(),
  });

  const { data: gtmData } = useQuery({
    queryKey: ["gtm-all"],
    queryFn: () => api.marketGtmAll(),
  });

  const models = {};
  (modelsData?.models || []).forEach((m) => { models[m.vertical] = m; });

  const handleTrain = async (vertical) => {
    setTrainingVertical(vertical);
    setTrainingResult(null);
    try {
      const r = await api.trainVertical(vertical, { epochs: 50, n_synthetic: 300, test_mode: true });
      setTrainingResult(r);
      refetchModels();
    } catch (e) {
      setTrainingResult({ error: e.message });
    } finally {
      setTrainingVertical(null);
    }
  };

  const handleInfer = async (vertical) => {
    setInferringVertical(vertical);
    setInferResult(null);
    try {
      const r = await api.inferVertical(vertical, { frame_shape: [480, 640, 3] });
      setInferResult({ vertical, ...r });
    } catch (e) {
      setInferResult({ error: e.message });
    } finally {
      setInferringVertical(null);
    }
  };

  const tabs = [
    { id: "models", label: "🤖 AI Models" },
    { id: "pricing", label: "💰 Pricing Tiers" },
    { id: "gtm", label: "🚀 Go-to-Market" },
  ];

  return (
    <div className="min-h-screen bg-gradient-to-br from-indigo-50 via-violet-50 to-cyan-50 p-6">
      {/* Hero */}
      <div className="mb-8 rounded-3xl bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 p-8 text-white shadow-xl">
        <h1 className="mb-2 text-3xl font-black tracking-tight">🧠 Vertical AI Studio</h1>
        <p className="text-lg opacity-90">
          Train, test & deploy custom AI models for each business vertical. Dominate every market.
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          {VERTICALS.map((v) => (
            <span key={v} className="rounded-full bg-white/20 px-3 py-1 text-sm font-semibold backdrop-blur">
              {VERTICAL_META[v].icon} {VERTICAL_META[v].label}
            </span>
          ))}
        </div>
      </div>

      {/* Tabs */}
      <div className="mb-6 flex gap-2">
        {tabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setActiveTab(t.id)}
            className={`rounded-xl px-4 py-2 text-sm font-bold transition ${
              activeTab === t.id
                ? "bg-indigo-600 text-white shadow"
                : "bg-white/80 text-slate-600 hover:bg-indigo-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Models Tab */}
      {activeTab === "models" && (
        <>
          <div className="mb-6 grid gap-5 md:grid-cols-2 xl:grid-cols-3">
            {VERTICALS.map((v) => (
              <VerticalCard
                key={v}
                vertical={v}
                model={models[v]}
                onTrain={handleTrain}
                onInfer={handleInfer}
                training={trainingVertical === v}
                inferring={inferringVertical === v}
              />
            ))}
          </div>

          {/* Training Result */}
          {trainingResult && (
            <div className="mb-6 rounded-2xl border border-green-200 bg-green-50 p-5 shadow">
              <h3 className="mb-2 text-base font-bold text-green-800">
                ✅ Training Complete — {trainingResult.vertical?.toUpperCase()}
              </h3>
              {trainingResult.error ? (
                <p className="text-red-600">{trainingResult.error}</p>
              ) : (
                <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                  <Stat label="mAP@50" value={`${((trainingResult.model?.final_mAP50 || 0) * 100).toFixed(1)}%`} />
                  <Stat label="mAP@75" value={`${((trainingResult.model?.final_mAP75 || 0) * 100).toFixed(1)}%`} />
                  <Stat label="Samples" value={trainingResult.model?.training_samples ?? "—"} />
                  <Stat label="CPU ms" value={trainingResult.model?.inference_ms_cpu ?? "—"} />
                </div>
              )}
            </div>
          )}

          {/* Inference Result */}
          {inferResult && (
            <div className="mb-6 rounded-2xl border border-cyan-200 bg-cyan-50 p-5 shadow">
              <h3 className="mb-2 text-base font-bold text-cyan-800">
                🔍 Inference Result — {inferResult.vertical?.toUpperCase()}
              </h3>
              {inferResult.error ? (
                <p className="text-red-600">{inferResult.error}</p>
              ) : (
                <>
                  <p className="mb-2 text-sm text-cyan-700">
                    <strong>{inferResult.total_detections}</strong> detections ·{" "}
                    <strong className="text-red-600">{inferResult.alerts?.length}</strong> alerts
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {(inferResult.detections || []).map((d, i) => (
                      <span
                        key={i}
                        className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                          d.is_critical
                            ? "bg-red-100 text-red-700"
                            : d.is_alert
                            ? "bg-amber-100 text-amber-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {d.class_name} ({(d.confidence * 100).toFixed(0)}%)
                        {d.is_critical && " 🔴"}
                        {d.is_alert && !d.is_critical && " ⚠️"}
                      </span>
                    ))}
                    {(inferResult.detections || []).length === 0 && (
                      <span className="text-sm text-slate-500">No objects detected</span>
                    )}
                  </div>
                </>
              )}
            </div>
          )}
        </>
      )}

      {/* Pricing Tab */}
      {activeTab === "pricing" && (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
          {(tiersData?.tiers || []).map((tier) => (
            <PricingTierCard key={tier.tier_key} tier={tier} />
          ))}
        </div>
      )}

      {/* GTM Tab */}
      {activeTab === "gtm" && (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {VERTICALS.map((v) => {
            const gtm = gtmData?.[v];
            if (!gtm) return null;
            const meta = VERTICAL_META[v];
            return (
              <div key={v} className="rounded-2xl border border-white/60 bg-white/80 p-5 shadow-lg backdrop-blur">
                <div className="mb-3 flex items-center gap-2">
                  <span className="text-2xl">{meta.icon}</span>
                  <h3 className="text-base font-extrabold text-slate-800">{meta.label}</h3>
                </div>
                <p className="mb-3 rounded-xl bg-indigo-50 p-3 text-xs font-semibold italic text-indigo-700">
                  "{gtm.usp}"
                </p>
                <div className="mb-3 space-y-1.5 text-xs">
                  <p><span className="font-semibold text-slate-500">ROI:</span> <span className="text-green-700 font-bold">{gtm.avg_roi_months} months</span></p>
                  <p><span className="font-semibold text-slate-500">Tier:</span> {gtm.recommended_tier}</p>
                  <p className="font-semibold text-slate-500">Pain points:</p>
                  <ul className="ml-2 space-y-0.5">
                    {(gtm.primary_pain_points || []).map((p, i) => (
                      <li key={i} className="text-slate-600">• {p}</li>
                    ))}
                  </ul>
                  {gtm.case_study && (
                    <p className="mt-2 rounded-lg bg-green-50 p-2 text-green-800">
                      📊 {gtm.case_study}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap gap-1">
                  {(gtm.target_customers || []).map((c, i) => (
                    <Badge key={i} text={c} variant="success" />
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
