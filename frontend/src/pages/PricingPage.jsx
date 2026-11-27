import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api.js";

export default function PricingPage() {
  const { data, isLoading } = useQuery({ queryKey: ["publicPricing"], queryFn: api.publicPricing });
  const plans = data?.plans || [];

  return (
    <div className="space-y-8 animate-slide-up">
      <div className="text-center">
        <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-bold uppercase tracking-wider text-indigo-700">
          Transparent SMB Pricing · Zero Hardware Lock-In
        </span>
        <h2 className="mt-3 text-3xl font-extrabold text-slate-900">
          Turn Any Existing CCTV Camera Into a Daily Profit &amp; Safety Report
        </h2>
        <p className="mt-2 text-sm text-slate-500">
          Public flat pricing per camera per month. No quote-only gates. Cancel anytime.
        </p>
      </div>

      {isLoading ? (
        <div className="p-10 text-center text-slate-500">Loading plans...</div>
      ) : (
        <div className="grid gap-6 md:grid-cols-3">
          {plans.map((p, idx) => (
            <div
              key={p.id}
              className={`glass-panel card-3d flex flex-col justify-between rounded-3xl border p-6 ${
                idx === 1 ? "border-indigo-400 ring-2 ring-indigo-500/20" : "border-slate-200"
              }`}
            >
              <div>
                <h3 className="text-lg font-extrabold text-slate-900">{p.name}</h3>
                <p className="mt-2 text-4xl font-extrabold text-indigo-600">
                  ₹{p.price_per_camera_month}
                  <span className="text-xs font-semibold text-slate-400"> / cam / month</span>
                </p>
                <ul className="mt-5 space-y-2.5 text-xs font-semibold text-slate-700">
                  {p.features.map((f, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="text-emerald-600">✓</span>
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <Link
                to="/register"
                className="btn-3d mt-6 block rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-center text-xs font-bold text-white shadow-md"
              >
                Start Free Trial
              </Link>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
