import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api.js";

const SAMPLE_CSV = `receipt_id,exception_type,amount_rupees
BILL-1042,void,450
BILL-1049,no_sale_drawer,800
BILL-1055,discount,220`;

export default function OperationsPage() {
  const qc = useQueryClient();
  const [csvText, setCsvText] = useState(SAMPLE_CSV);
  const [selectedCam, setSelectedCam] = useState("");
  const [checkName, setCheckName] = useState("Morning Shutter Open");
  const [expectedState, setExpectedState] = useState("open");
  const [ruleName, setRuleName] = useState("");
  const [kpiLabel, setKpiLabel] = useState("");
  const [triggerType, setTriggerType] = useState("intrusion");
  const [rupeeImpact, setRupeeImpact] = useState("200");

  const { data: camsData } = useQuery({ queryKey: ["cameras"], queryFn: api.listCameras });
  const { data: benchData } = useQuery({ queryKey: ["benchmarks"], queryFn: api.siteBenchmarks });
  const { data: posData } = useQuery({ queryKey: ["posExceptions"], queryFn: api.listPosExceptions });
  const { data: sopData } = useQuery({ queryKey: ["spotChecks"], queryFn: api.listSpotChecks });
  const { data: rulesData } = useQuery({ queryKey: ["customRules"], queryFn: api.listCustomRules });
  const { data: casesData } = useQuery({ queryKey: ["cases"], queryFn: () => api.listCases() });

  const importMut = useMutation({
    mutationFn: () => api.importPosCsv(csvText),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["posExceptions"] });
      qc.invalidateQueries({ queryKey: ["benchmarks"] });
    },
  });

  const sopMut = useMutation({
    mutationFn: (camId) =>
      api.runSpotCheck({
        camera_id: Number(camId),
        check_name: checkName,
        expected_state: expectedState,
        simulate_spot_check: true,
        simulate_bright: expectedState !== "closed",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["spotChecks"] });
      qc.invalidateQueries({ queryKey: ["benchmarks"] });
    },
  });

  const createRuleMut = useMutation({
    mutationFn: api.createCustomRule,
    onSuccess: () => {
      setRuleName("");
      setKpiLabel("");
      qc.invalidateQueries({ queryKey: ["customRules"] });
    },
  });

  const deleteRuleMut = useMutation({
    mutationFn: api.deleteCustomRule,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["customRules"] }),
  });

  const updateCaseMut = useMutation({
    mutationFn: ({ id, status }) => api.updateCase(id, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cases"] }),
  });

  const cameras = camsData?.cameras || [];
  const benchmarks = benchData?.benchmarks || [];
  const exceptions = posData?.exceptions || [];
  const spotChecks = sopData?.spot_checks || [];
  const customRules = rulesData?.rules || [];
  const cases = casesData?.cases || [];

  return (
    <div className="space-y-8 animate-slide-up">
      <div>
        <h2 className="text-2xl font-extrabold text-slate-900">
          Operations · POS Matching, SOP Spot Checks &amp; Benchmarks
        </h2>
        <p className="text-sm text-slate-500">
          Link billing exceptions to camera clips, run automated SOP audits, and rank outlets fairly.
        </p>
      </div>

      {/* Multi-Branch Benchmarks */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <h3 className="text-base font-extrabold text-slate-900">Multi-Branch Outlet Ranking</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-100 text-slate-500">
              <tr>
                <th className="py-2">Rank</th>
                <th className="py-2">Site</th>
                <th className="py-2">Cameras</th>
                <th className="py-2">Uptime</th>
                <th className="py-2">SOP Pass</th>
                <th className="py-2">POS Exceptions</th>
                <th className="py-2">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-semibold text-slate-700">
              {benchmarks.map((b, i) => (
                <tr key={b.site_id}>
                  <td className="py-2.5 font-extrabold text-indigo-600">#{i + 1}</td>
                  <td className="py-2.5">{b.site_name}</td>
                  <td className="py-2.5">{b.cameras_count}</td>
                  <td className="py-2.5">{b.uptime_pct}%</td>
                  <td className="py-2.5">{b.sop_pass_pct}%</td>
                  <td className="py-2.5 text-rose-600">₹{b.pos_exceptions_rupees}</td>
                  <td className="py-2.5 font-extrabold text-emerald-600">{b.overall_score}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* POS Exception Matcher */}
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-extrabold text-slate-900">POS Billing Exception Matcher</h3>
              <p className="text-xs text-slate-500">
                Total: ₹{posData?.total_rupees || 0} · Matched to video: {posData?.matched_count || 0}
              </p>
            </div>
            <button
              onClick={() => importMut.mutate()}
              className="btn-3d rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-bold text-white"
            >
              Import &amp; Match CSV
            </button>
          </div>
          <textarea
            rows={4}
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 p-3 font-mono text-xs"
          />
          <ul className="max-h-48 space-y-2 overflow-y-auto text-xs">
            {exceptions.map((ex) => (
              <li key={ex.id} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <div>
                  <span className="font-bold text-slate-800">{ex.external_ref}</span>
                  <span className="ml-2 uppercase text-indigo-600">{ex.exception_type}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-bold text-rose-600">₹{ex.amount_rupees}</span>
                  <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700">
                    {ex.matched_event_id ? `Event #${ex.matched_event_id}` : "Unmatched"}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </div>

        {/* AI SOP Spot Checks */}
        <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-extrabold text-slate-900">Scheduled AI SOP Spot Checks</h3>
              <p className="text-xs text-slate-500">Pass rate: {sopData?.pass_rate_pct ?? 100}%</p>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <select
              value={selectedCam || cameras[0]?.id || ""}
              onChange={(e) => setSelectedCam(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            >
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={checkName}
              onChange={(e) => setCheckName(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            />
            <select
              value={expectedState}
              onChange={(e) => setExpectedState(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
            >
              <option value="open">Expected: Open</option>
              <option value="closed">Expected: Closed</option>
              <option value="staffed">Expected: Staffed</option>
            </select>
          </div>
          <button
            onClick={() => {
              const cid = selectedCam || cameras[0]?.id;
              if (cid) sopMut.mutate(cid);
            }}
            disabled={cameras.length === 0}
            className="btn-3d rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white disabled:opacity-40"
          >
            Run Visual Spot Check
          </button>
          <ul className="max-h-48 space-y-2 overflow-y-auto text-xs">
            {spotChecks.map((sc) => (
              <li key={sc.id} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <div>
                  <span className="font-bold text-slate-800">{sc.check_name}</span>
                  <p className="text-[11px] text-slate-500">{sc.detail}</p>
                </div>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                    sc.status === "pass" ? "bg-emerald-100 text-emerald-700" : "bg-rose-100 text-rose-700"
                  }`}
                >
                  {sc.status}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Phase 7: Custom Business Rule & KPI Builder */}
      <div className="glass-panel card-3d rounded-3xl border border-indigo-200 p-6 space-y-4">
        <div>
          <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
            Phase 7 · Custom Business Feature Builder
          </span>
          <h3 className="mt-1 text-base font-extrabold text-slate-900">
            Add Your Own Custom Tracked Rules &amp; KPIs
          </h3>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (ruleName.trim() && kpiLabel.trim()) {
              createRuleMut.mutate({
                name: ruleName.trim(),
                kpi_label: kpiLabel.trim(),
                trigger_type: triggerType,
                rupee_impact: Number(rupeeImpact) || 100,
              });
            }
          }}
          className="grid gap-2 sm:grid-cols-5"
        >
          <input
            type="text"
            value={ruleName}
            onChange={(e) => setRuleName(e.target.value)}
            placeholder="Rule name (e.g. Back Gate Night)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs sm:col-span-2"
          />
          <input
            type="text"
            value={kpiLabel}
            onChange={(e) => setKpiLabel(e.target.value)}
            placeholder="KPI (e.g. Unattended Counter)"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          />
          <select
            value={triggerType}
            onChange={(e) => setTriggerType(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
          >
            <option value="intrusion">Trigger: Intrusion</option>
            <option value="line">Trigger: Line Cross</option>
            <option value="count">Trigger: Queue Count</option>
            <option value="ppe">Trigger: PPE Check</option>
          </select>
          <button type="submit" className="btn-3d rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white">
            + Add Rule
          </button>
        </form>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {customRules.map((r) => (
            <div key={r.id} className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-3.5 text-xs">
              <div>
                <p className="font-bold text-slate-900">{r.name}</p>
                <p className="text-slate-500">
                  KPI: {r.kpi_label} · {r.trigger_type} · ₹{r.rupee_impact}
                </p>
              </div>
              <button
                onClick={() => deleteRuleMut.mutate(r.id)}
                className="font-bold text-rose-500 hover:text-rose-700"
              >
                Delete
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Phase 9: Incident Case Management */}
      <div className="glass-panel card-3d rounded-3xl border border-slate-200 p-6 space-y-4">
        <div>
          <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-bold text-amber-700">
            Phase 9 · Incident Case Management
          </span>
          <h3 className="mt-1 text-base font-extrabold text-slate-900">
            Tracked Cases ({cases.length})
          </h3>
        </div>
        {cases.length === 0 ? (
          <p className="text-xs text-slate-500">
            No cases yet. Click &ldquo;Open Incident Case&rdquo; on any event in the Events Timeline.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {cases.map((c) => (
              <div key={c.id} className="rounded-2xl border border-slate-200 bg-white p-4 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900">{c.title}</span>
                  <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-bold uppercase text-indigo-700">
                    {c.status}
                  </span>
                </div>
                <div className="flex gap-1.5">
                  {["open", "assigned", "resolved"].map((st) => (
                    <button
                      key={st}
                      onClick={() => updateCaseMut.mutate({ id: c.id, status: st })}
                      className={`flex-1 rounded-lg border py-1 text-[11px] font-bold capitalize ${
                        c.status === st ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-slate-50 text-slate-600"
                      }`}
                    >
                      {st}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
