import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "../components/ui.jsx";

// Phase 12: prices come from the owner's Razorpay plans (BILLING_PLANS on the server). Nothing is written here,
// so this page can never show a price or a feature CamTrack does not have.
const PERIOD = { daily: "day", weekly: "week", monthly: "month", yearly: "year" };

export default function PricingPage() {
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["publicPricing"], queryFn: api.publicPricing });
  const plans = data?.plans || [];

  return (
    <div className="space-y-6">
      <PageHeader title="Pricing" subtitle="Priced per camera. CamTrack works with the cameras you already have." />
      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2"><Skeleton className="h-40 w-full" /><Skeleton className="h-40 w-full" /></div>
      ) : isError ? (
        <ErrorState onRetry={refetch} />
      ) : !data?.prices_set ? (
        <EmptyState title="Prices not set yet" action={<Link to="/register" className="btn btn-primary">Create an account</Link>}>
          Ask CamTrack for a quote.
        </EmptyState>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2" data-testid="pricing-plans">
          {plans.map((p) => (
            <div key={p.key} className="card flex flex-col justify-between gap-4 p-5" data-testid="pricing-plan">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">{p.name}</h2>
                <p className="mt-2 text-3xl font-bold tabular-nums text-slate-900">
                  ₹{p.inr_per_camera.toLocaleString("en-IN")}
                  <span className="text-sm font-medium text-slate-600"> per camera per {PERIOD[p.period] || p.period}</span>
                </p>
                {p.notes && <p className="mt-2 text-sm text-slate-700">{p.notes}</p>}
              </div>
              <Link to="/register" className="btn btn-primary self-start">Create an account</Link>
            </div>
          ))}
          {data.test_mode && (
            <p className="text-sm text-slate-600 sm:col-span-2">Test mode: no real money is charged.</p>
          )}
        </div>
      )}
    </div>
  );
}
