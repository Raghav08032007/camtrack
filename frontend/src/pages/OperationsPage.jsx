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
  const { data: catData } = useQuery({ queryKey: ["verticalCatalogue"], queryFn: api.verticalCatalogue });
  const { data: rosterData } = useQuery({ queryKey: ["staffRoster"], queryFn: api.listStaffRoster });
  const { data: shiftData } = useQuery({ queryKey: ["staffShifts"], queryFn: () => api.staffShiftSummary(24) });

  const [staffName, setStaffName] = useState("");
  const [badgeCode, setBadgeCode] = useState("");
  const [staffConsent, setStaffConsent] = useState(false);

  const reviewExcMut = useMutation({
    mutationFn: ({ id, status }) => api.reviewPosException(id, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["posExceptions"] }),
  });
  const addStaffMut = useMutation({
    mutationFn: () => api.addStaffMember({ name: staffName, badge_code: badgeCode, consent_granted: staffConsent }),
    onSuccess: () => {
      setStaffName("");
      setBadgeCode("");
      setStaffConsent(false);
      qc.invalidateQueries({ queryKey: ["staffRoster"] });
    },
  });
  const checkInMut = useMutation({
    mutationFn: (staff_id) => api.staffCheckIn({ staff_id, method: "badge" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staffShifts"] }),
  });
  const checkOutMut = useMutation({
    mutationFn: (checkin_id) => api.staffCheckOut(checkin_id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staffShifts"] }),
  });

  const [quizBiz, setQuizBiz] = useState("retail");
  const [quizLoc, setQuizLoc] = useState("counter");
  const [quizLight, setQuizLight] = useState("good");
  const [quizPos, setQuizPos] = useState(false);
  const [quizGoals, setQuizGoals] = useState(["queue_wait", "after_hours"]);
  const [locTpl, setLocTpl] = useState("in_tn");
  const [locMsg, setLocMsg] = useState("");

  const recMut = useMutation({
    mutationFn: () =>
      api.recommendMetrics({
        business_type: quizBiz,
        camera_location: quizLoc,
        lighting: quizLight,
        has_pos_csv: quizPos,
        goals: quizGoals,
        location_template_id: locTpl,
      }),
  });
  const tplMut = useMutation({
    mutationFn: () => api.applyLocationTemplate({ template_id: locTpl }),
    onSuccess: (res) => {
      setLocMsg(`Applied ${res.template.label} (quiet hours ${res.template.quiet_hours_start}:00–${res.template.quiet_hours_end}:00)`);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });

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
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-semibold text-slate-700">
              {benchmarks.map((b, i) => (
                <tr key={b.site_id}>
                  <td className="py-2.5 font-extrabold text-indigo-600">#{i + 1}</td>
                  <td className="py-2.5">{b.site_name}</td>
                  <td className="py-2.5">{b.cameras_count}</td>
                  <td className="py-2.5">{b.uptime_pct == null ? "No data" : `${b.uptime_pct}%`}</td>
                  <td className="py-2.5">{b.sop_pass_pct == null ? "No data" : `${b.sop_pass_pct}%`}</td>
                  <td className="py-2.5 text-rose-600">₹{b.pos_exceptions_rupees}</td>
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
                Total: ₹{posData?.total_rupees || 0} · Matched: {posData?.matched_count || 0} · Confirmed: {posData?.confirmed_count || 0} · Dismissed: {posData?.dismissed_count || 0}{posData?.false_flag_rate_pct != null ? ` (${posData.false_flag_rate_pct}% false-flag)` : ""}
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
              <li key={ex.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-3 py-2">
                <div>
                  <span className="font-bold text-slate-800">{ex.external_ref}</span>
                  <span className="ml-2 uppercase text-indigo-600">{ex.exception_type}</span>
                  <span className="ml-2 text-[10px] font-semibold text-slate-500">[{ex.review_status}]</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="font-bold text-rose-600">₹{ex.amount_rupees}</span>
                  <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700">
                    {ex.matched_event_id ? `Event #${ex.matched_event_id}` : "Unmatched"}
                  </span>
                  <button type="button" onClick={() => reviewExcMut.mutate({ id: ex.id, status: "confirmed" })} className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-bold text-indigo-800">Confirm</button>
                  <button type="button" onClick={() => reviewExcMut.mutate({ id: ex.id, status: "dismissed" })} className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-bold text-slate-700">Dismiss</button>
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
              <p className="text-xs text-slate-500">Pass rate: {sopData?.pass_rate_pct == null ? "No data" : `${sopData?.pass_rate_pct}%`}</p>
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

      {/* Phase 5: Business Pack, Location Template & Metric Recommender */}
      <div className="glass-panel card-3d rounded-3xl border border-indigo-200 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
              Phase 5 · Business Packs &amp; Metric Recommender
            </span>
            <h3 className="mt-1 text-base font-extrabold text-slate-900">
              Onboarding Quiz, Location Templates &amp; Metric Reliability Catalogue
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={locTpl}
              onChange={(e) => setLocTpl(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5"
            >
              {(catData?.location_templates || []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => tplMut.mutate()}
              disabled={tplMut.isPending}
              className="rounded-xl bg-slate-800 px-3 py-1.5 font-bold text-white disabled:opacity-40"
            >
              Apply Location Template
            </button>
          </div>
        </div>
        {locMsg && <p className="text-xs font-semibold text-emerald-700">{locMsg}</p>}

        <div className="grid gap-3 sm:grid-cols-4 text-xs">
          <select value={quizBiz} onChange={(e) => setQuizBiz(e.target.value)} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
            <option value="retail">Retail / Shop</option>
            <option value="restaurant">Restaurant / Cafe</option>
            <option value="industrial">Factory / Warehouse / Gate</option>
          </select>
          <select value={quizLoc} onChange={(e) => setQuizLoc(e.target.value)} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
            <option value="counter">Counter / Billing</option>
            <option value="entrance">Entrance / Door</option>
            <option value="dining">Dining / Floor</option>
            <option value="gate_dock">Loading Gate / Dock</option>
          </select>
          <select value={quizLight} onChange={(e) => setQuizLight(e.target.value)} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
            <option value="good">Good Lighting</option>
            <option value="low_light">Low Light / Night IR</option>
          </select>
          <label className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-semibold text-slate-700">
            <input type="checkbox" checked={quizPos} onChange={(e) => setQuizPos(e.target.checked)} />
            Have POS / KDS CSV
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {[
            ["queue_wait", "Queue & Wait"],
            ["footfall", "Footfall"],
            ["after_hours", "After-Hours"],
            ["staff_coverage", "Counter Coverage"],
            ["pos_audit", "POS Correlation"],
            ["safety_gate", "Gate & Safety"],
          ].map(([gid, glabel]) => {
            const active = quizGoals.includes(gid);
            return (
              <button
                key={gid}
                type="button"
                onClick={() => setQuizGoals((prev) => (active ? prev.filter((x) => x !== gid) : [...prev, gid]))}
                className={`rounded-lg border px-2.5 py-1 font-semibold ${active ? "border-indigo-600 bg-indigo-50 text-indigo-800" : "border-slate-200 bg-white text-slate-600"}`}
              >
                {glabel}
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => recMut.mutate()}
            disabled={recMut.isPending}
            className="ml-auto btn-3d rounded-xl bg-indigo-600 px-4 py-2 font-bold text-white disabled:opacity-40"
          >
            {recMut.isPending ? "Recommending…" : "Recommend 5–8 Metrics"}
          </button>
        </div>

        {recMut.data && (
          <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs">
            <p className="font-bold text-slate-900">
              Recommended {recMut.data.recommended_count} metrics for {recMut.data.business_type}
            </p>
            <p className="text-amber-800">{recMut.data.honesty_note}</p>
            {recMut.data.warnings?.map((w, i) => (
              <p key={i} className="text-amber-700">⚠ {w}</p>
            ))}
            <div className="grid gap-2 sm:grid-cols-2">
              {recMut.data.recommended_metrics.map((m) => (
                <div key={m.id} className="rounded-xl border border-slate-200 bg-white p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{m.name}</span>
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                      {m.reliability_grade}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">{m.known_limits}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Phase 6: Opt-In Staff Roster & Consent-Based Shift Presence */}
      <div className="glass-panel card-3d rounded-3xl border border-emerald-200 p-6 space-y-4">
        <div>
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
            Phase 6 · Opt-In Staff Roster &amp; Time-at-Post
          </span>
          <h3 className="mt-1 text-base font-extrabold text-slate-900">
            Badge / QR Check-In &amp; Shift Presence Summary
          </h3>
          <p className="text-xs text-slate-500">
            {rosterData?.policy_note || "Opt-in badge/QR/roster presence only. No face recognition or per-employee efficiency scores."}
          </p>
        </div>
        <div className="grid gap-2 sm:grid-cols-4 text-xs">
          <input value={staffName} onChange={(e) => setStaffName(e.target.value)} placeholder="Staff name" className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2" />
          <input value={badgeCode} onChange={(e) => setBadgeCode(e.target.value)} placeholder="Badge / QR code" className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2" />
          <label className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-semibold text-slate-700">
            <input type="checkbox" checked={staffConsent} onChange={(e) => setStaffConsent(e.target.checked)} />
            Staff Consent Recorded
          </label>
          <button
            type="button"
            disabled={!staffName.trim() || !badgeCode.trim() || addStaffMut.isPending}
            onClick={() => addStaffMut.mutate()}
            className="btn-3d rounded-xl bg-emerald-600 px-3 py-2 font-bold text-white disabled:opacity-40"
          >
            + Add to Roster
          </button>
        </div>
        {!!(rosterData?.roster || []).length && (
          <div className="flex flex-wrap gap-2 text-xs">
            {rosterData.roster.map((m) => (
              <div key={m.id} className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-1.5">
                <span className="font-bold">{m.name}</span>
                <span className="font-mono text-slate-500">[{m.badge_code}]</span>
                <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${m.consent_granted ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
                  {m.consent_granted ? "Opted-In" : "No Consent"}
                </span>
                <button
                  type="button"
                  disabled={!m.consent_granted || checkInMut.isPending}
                  onClick={() => checkInMut.mutate(m.id)}
                  className="rounded bg-indigo-50 px-2 py-0.5 font-bold text-indigo-700 disabled:opacity-40"
                >
                  Check In
                </button>
              </div>
            ))}
          </div>
        )}
        {!!(shiftData?.summaries || []).length && (
          <div className="grid gap-2 sm:grid-cols-2 text-xs">
            {shiftData.summaries.slice(0, 6).map((s) => (
              <div key={s.checkin_id} className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div>
                  <p className="font-bold text-slate-900">{s.staff_name} ({s.badge_code})</p>
                  <p className="text-slate-600">
                    Shift: {s.shift_minutes}m · At post: {s.time_at_post_minutes ?? "—"}m · Away: {s.away_from_post_minutes ?? "—"}m
                  </p>
                </div>
                {!s.checked_out_at && (
                  <button type="button" onClick={() => checkOutMut.mutate(s.checkin_id)} className="rounded-lg bg-slate-800 px-2.5 py-1 font-bold text-white">
                    Check Out
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
