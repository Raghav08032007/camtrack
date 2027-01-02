const API_BASE = import.meta.env.VITE_API_BASE || "/api";

export function getToken() {
  return localStorage.getItem("ct_access_token") || "";
}

export function setTokens(access, refresh) {
  if (access) localStorage.setItem("ct_access_token", access);
  if (refresh) localStorage.setItem("ct_refresh_token", refresh);
}

export function clearTokens() {
  localStorage.removeItem("ct_access_token");
  localStorage.removeItem("ct_refresh_token");
}

// These work without a login, so an old login left in this browser is not sent along
const NO_LOGIN = ["/auth/login", "/auth/register", "/auth/options", "/auth/forgot-password", "/auth/reset-password", "/auth/mfa/verify"];

async function request(path, options = {}) {
  const token = NO_LOGIN.includes(path) ? "" : getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  let res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401 && localStorage.getItem("ct_refresh_token") && !path.startsWith("/auth/")) {
    const refRes = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { Authorization: `Bearer ${localStorage.getItem("ct_refresh_token")}` },
    });
    if (refRes.ok) {
      const refData = await refRes.json();
      setTokens(refData.access_token, null);
      headers.Authorization = `Bearer ${refData.access_token}`;
      res = await fetch(`${API_BASE}${path}`, { ...options, headers });
    } else if (refRes.status === 401) {
      clearTokens();
      // The sign-in is over, for example because the password was changed on another device
      window.dispatchEvent(new Event("camtrack:signed-out"));
    }
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || data.fix_message || `Request failed (${res.status})`);
    err.status = res.status;
    err.reasonCode = data.reason_code || data.error_code || null;
    err.waitSeconds = data.wait_seconds || 0;
    throw err;
  }
  return data;
}

export const api = {
  register: (payload) => request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) => request("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request("/auth/me"),
  authOptions: () => request("/auth/options"),
  confirmEmail: (code) => request("/auth/confirm-email", { method: "POST", body: JSON.stringify({ code }) }),
  sendConfirmEmail: (payload) => request("/auth/confirm-email/send", { method: "POST", body: JSON.stringify(payload) }),
  forgotPassword: (payload) => request("/auth/forgot-password", { method: "POST", body: JSON.stringify(payload) }),
  resetPassword: (payload) => request("/auth/reset-password", { method: "POST", body: JSON.stringify(payload) }),
  featureRegistry: () => request("/features/registry"),
  dashboard: () => request("/dashboard"),
  operationalSummary: (cameraId) => request(`/operational/summary?camera_id=${cameraId}`),
  operationalMetrics: (cameraId, hours = 24) => request(`/operational/metrics?camera_id=${cameraId}&hours=${hours}`),
  operationalCorrelation: (cameraId, hours = 24) => request(`/operational/correlation?camera_id=${cameraId}&hours=${hours}`),
  importDeliveredOrders: (payload) => request("/operational/orders/import", {method: "POST", body: JSON.stringify(payload)}),
  operationalRules: () => request("/operational/rules"),
  operationalRuleTuning: (cameraId) => request(`/operational/rules/tuning${cameraId ? `?camera_id=${cameraId}` : ""}`),
  proposeOperationalRule: (requirement) => request("/operational/rules/propose", {method: "POST", body: JSON.stringify({ requirement })}),
  runOperationalSample: (cameraId, autoSetupZones = true) => request("/operational/sample-run", {method: "POST", body: JSON.stringify({ camera_id: Number(cameraId), auto_setup_zones: autoSetupZones })}),
  createOperationalRule: (payload) => request("/operational/rules", {method: "POST", body: JSON.stringify(payload)}),
  deleteOperationalRule: (id) => request(`/operational/rules/${id}`, {method: "DELETE"}),
  signageTemplate: () => request("/org/signage-template"),
  searchEvents: (q) => request(`/events/search?q=${encodeURIComponent(q)}`),
  listSites: () => request("/sites"),
  createSite: (payload) => request("/sites", { method: "POST", body: JSON.stringify(payload) }),
  deleteSite: (id) => request(`/sites/${id}`, { method: "DELETE" }),
  issuePairingCode: (siteId) => request(`/sites/${siteId}/pairing-code`, { method: "POST", body: JSON.stringify({}) }),
  listCameras: () => request("/cameras"),
  getCamera: (id) => request(`/cameras/${id}`),
  createCamera: (payload) => request("/cameras", { method: "POST", body: JSON.stringify(payload) }),
  deleteCamera: (id) => request(`/cameras/${id}`, { method: "DELETE" }),
  testRawUrl: (rtsp_url) => request("/cameras/test-url", { method: "POST", body: JSON.stringify({ rtsp_url }) }),
  scanCameraQr: (payload) => request("/cameras/scan-qr", { method: "POST", body: JSON.stringify(payload) }),
  testCamera: (id) => request(`/cameras/${id}/test`, { method: "POST" }),
  createZone: (camId, payload) => request(`/cameras/${camId}/zones`, { method: "POST", body: JSON.stringify(payload) }),
  deleteZone: (zoneId) => request(`/zones/${zoneId}`, { method: "DELETE" }),
  listEvents: (params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return request(`/events${q ? `?${q}` : ""}`);
  },
  eventTypes: () => request("/events/types"),
  eventTimeline: (params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return request(`/events/timeline?${q}`);
  },
  getEvent: (id) => request(`/events/${id}`),
  setCameraRecording: (id, enabled) =>
    request(`/cameras/${id}/recording`, { method: "PUT", body: JSON.stringify({ enabled }) }),
  feedbackEvent: (id, feedback) =>
    request(`/events/${id}/feedback`, { method: "PATCH", body: JSON.stringify({ feedback }) }),
  listAgents: () => request("/edge-agents"),
  rtspLibrary: () => request("/rtsp-library"),
  createAgentCommand: (agentId, kind, payload = {}) =>
    request(`/edge-agents/${agentId}/commands`, { method: "POST", body: JSON.stringify({ kind, payload }) }),
  getAgentCommand: (agentId, commandId) => request(`/edge-agents/${agentId}/commands/${commandId}`),
  addCameraFromProbe: (siteId, payload) =>
    request(`/sites/${siteId}/cameras/from-probe`, { method: "POST", body: JSON.stringify(payload) }),
  sendTestAlert: (cameraId) => request(`/cameras/${cameraId}/test-alert`, { method: "POST", body: JSON.stringify({}) }),
  createAgent: (payload) => request("/edge-agents", { method: "POST", body: JSON.stringify(payload) }),
  replaceAgent: (id, oldId) => request(`/edge-agents/${id}/replace`, { method: "POST", body: JSON.stringify({ old_agent_id: oldId }) }),
  deleteAgent: (id) => request(`/edge-agents/${id}`, { method: "DELETE" }),
  getAlertSettings: () => request("/settings/alerts"),
  saveAlertSettings: (payload) => request("/settings/alerts", { method: "PUT", body: JSON.stringify(payload) }),
  testTelegramAlert: () => request("/settings/alerts/test-telegram", { method: "POST", body: JSON.stringify({}) }),
  integrationsStatus: () => request("/integrations/status"),
  // Phase 4: alert rules, channels, delivery log, period reports
  metricCatalogue: () => request("/metrics/catalogue"),
  listAlertRules: () => request("/alert-rules"),
  createAlertRule: (payload) => request("/alert-rules", { method: "POST", body: JSON.stringify(payload) }),
  updateAlertRule: (id, payload) => request(`/alert-rules/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteAlertRule: (id) => request(`/alert-rules/${id}`, { method: "DELETE" }),
  alertRuleStats: (days = 7) => request(`/alert-rules/stats?days=${days}`),
  alertDeliveries: (limit = 50) => request(`/alert-deliveries?limit=${limit}`),
  eventDeliveries: (eventId) => request(`/events/${eventId}/deliveries`),
  listAlertChannels: () => request("/alert-channels"),
  saveEmailChannel: (payload) => request("/alert-channels/email", { method: "PUT", body: JSON.stringify(payload) }),
  testAlertChannel: (id) => request(`/alert-channels/${id}/test`, { method: "POST", body: JSON.stringify({}) }),
  findTelegramChat: () => request("/alert-channels/telegram/find-chat", { method: "POST", body: JSON.stringify({}) }),
  pushPublicKey: () => request("/push/public-key"),
  addPushSubscription: (sub) => request("/push/subscriptions", { method: "POST", body: JSON.stringify(sub) }),
  removePushSubscription: (endpoint) =>
    request("/push/subscriptions", { method: "DELETE", body: JSON.stringify({ endpoint }) }),
  periodReport: (period = "day", date = "") => request(`/reports/period?period=${period}${date ? `&date=${date}` : ""}`),
  listModules: () => request("/modules"),
  dailyReport: () => request("/reports/daily"),
  leakageScore: () => request("/reports/leakage-score"),
  advisorSuggestions: (days = 14) => request(`/advisor/suggestions?days=${days}`),
  advisorProfile: () => request("/advisor/profile"),
  saveAdvisorProfile: (body) => request("/advisor/profile", { method: "PUT", body: JSON.stringify(body) }),
  advisorPacks: () => request("/advisor/packs"),
  advisorPack: (key) => request(`/advisor/packs/${key}`),
  applyAdvisorPack: (key, preview_token) => request(`/advisor/packs/${key}/apply`, { method: "POST", body: JSON.stringify({ confirm: true, preview_token }) }),
  checks: (show = "needs_look") => request(`/exceptions?show=${show}`),
  importPosExport: (body) => request("/exceptions/pos/import", { method: "POST", body: JSON.stringify(body) }),
  reviewCheck: (id, verdict, note = "") =>
    request(`/exceptions/${id}/review`, { method: "PATCH", body: JSON.stringify({ verdict, note }) }),
  importGateRegister: (body) => request("/exceptions/gate/register", { method: "POST", body: JSON.stringify(body) }),
  gateRegister: () => request("/exceptions/gate/register"),
  smartSearch: (q, limit = 50) => request(`/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  markSearchResult: (query, event_id, relevant) =>
    request("/search/feedback", { method: "POST", body: JSON.stringify({ query, event_id, relevant }) }),
  photoSearchStatus: () => request("/search/pictures/status"),
  photoSearch: (q) => request(`/search/pictures?q=${encodeURIComponent(q)}`),
  setPhotoSearch: (enabled) => request("/search/pictures/settings", { method: "PUT", body: JSON.stringify({ enabled }) }),
  searchPrecision: () => request("/search/precision"),
  vehicles: (params = {}) => request(`/vehicles?${new URLSearchParams(params)}`),
  vehicleLists: () => request("/vehicles/lists"),
  addVehicleListEntry: (body) => request("/vehicles/lists", { method: "POST", body: JSON.stringify(body) }),
  removeVehicleListEntry: (id) => request(`/vehicles/lists/${id}`, { method: "DELETE" }),
  setPlateReading: (enabled) =>
    request("/vehicles/settings", { method: "PUT", body: JSON.stringify({ plate_reading_enabled: enabled }) }),
  staffConsentNotice: (lang = "en") => request(`/staff/consent-notice?lang=${lang}`),
  setStaffConsent: (id, body) => request(`/staff/${id}/consent`, { method: "POST", body: JSON.stringify(body) }),
  assistantChat: (body) => request("/assistant/chat", { method: "POST", body: JSON.stringify(body) }),
  assistantConfirmRule: (body) => request("/assistant/rule-draft/confirm", { method: "POST", body: JSON.stringify(body) }),
  ruleChanges: (limit = 20) => request(`/alert-rules/changes?limit=${limit}`),
  undoRuleChange: (id) => request(`/alert-rules/changes/${id}/undo`, { method: "POST", body: "{}" }),
  ruleBaselines: (days = 7) => request(`/alert-rules/baseline?days=${days}`),
  ruleOrganize: () => request("/alert-rules/organize"),
  cameraSnapshotUrl: (id) => `${API_BASE}/cameras/${id}/snapshot`,
  assistantStatus: () => request("/assistant/status"),
  askCopilot: (question, use_ollama = false) =>
    request("/copilot/ask", { method: "POST", body: JSON.stringify({ question, use_ollama }) }),
  learningPrecision: () => request("/learning/precision"),
  // Camera checks: with no image the backend grabs a live snapshot from the camera.
  queueCheck: (camId) => request(`/cameras/${camId}/queue-check`, { method: "POST", body: JSON.stringify({}) }),
  safetyCheck: (camId, image_b64 = null) =>
    request(`/cameras/${camId}/safety-check`, { method: "POST", body: JSON.stringify(image_b64 ? { image_b64 } : {}) }),
  alprOcr: (payload) => request("/tools/alpr-ocr", { method: "POST", body: JSON.stringify(payload) }),
  onvifDiscover: (timeout_seconds = 1.5) =>
    request("/cameras/onvif-discover", { method: "POST", body: JSON.stringify({ timeout_seconds }) }),
  importPosCsv: (csv_text, site_id = null) =>
    request("/pos/import", { method: "POST", body: JSON.stringify({ csv_text, site_id }) }),
  listPosExceptions: () => request("/pos/exceptions"),
  reviewPosException: (id, review_status, review_notes = "") =>
    request(`/pos/exceptions/${id}/review`, { method: "PATCH", body: JSON.stringify({ review_status, review_notes }) }),
  listStaffRoster: () => request("/staff/roster"),
  addStaffMember: (payload) => request("/staff/roster", { method: "POST", body: JSON.stringify(payload) }),
  staffCheckIn: (payload) => request("/staff/checkin", { method: "POST", body: JSON.stringify(payload) }),
  staffCheckOut: (checkin_id) => request("/staff/checkout", { method: "POST", body: JSON.stringify({ checkin_id }) }),
  staffShiftSummary: (hours = 24) => request(`/staff/shift-summary?hours=${hours}`),
  runSpotCheck: (payload) => request("/spot-checks/run", { method: "POST", body: JSON.stringify(payload) }),
  listSpotChecks: () => request("/spot-checks"),
  siteBenchmarks: () => request("/benchmarks/sites"),
  createInstallerQr: (installer_name, base_url) =>
    request("/installer/qr", { method: "POST", body: JSON.stringify({ installer_name, base_url }) }),
  listInstallerTokens: () => request("/installer/tokens"),
  whatsappPreview: (lang = "en") => request(`/reports/whatsapp-preview?lang=${lang}`),
  publicPricing: () => request("/public/pricing"),
  dpdpPack: () => request("/compliance/dpdp-pack"),
  // Phase 12: billing (Razorpay Subscriptions), privacy, MFA and the audit log
  billingSubscription: () => request("/billing/subscription"),
  billingSubscribe: (plan_key, cameras) =>
    request("/billing/subscribe", { method: "POST", body: JSON.stringify({ plan_key, cameras }) }),
  billingCancel: () => request("/billing/cancel", { method: "POST" }),
  privacySummary: () => request("/privacy/summary"),
  privacyExport: () => request("/privacy/export"),
  deleteFootage: (payload) => request("/privacy/delete-footage", { method: "POST", body: JSON.stringify(payload) }),
  closeAccount: (payload) => request("/privacy/close-account", { method: "POST", body: JSON.stringify(payload) }),
  auditLogs: (params = {}) => request(`/audit-logs?${new URLSearchParams(params)}`),
  pilotStatus: () => request("/pilot"),
  pilotEnroll: (planned_days) => request("/pilot/enroll", { method: "POST", body: JSON.stringify({ planned_days, consent: true }) }),
  pilotEnd: () => request("/pilot/end", { method: "POST" }),
  pilotScorecard: () => request("/pilot/scorecard"),
  pilotCheckin: (payload) => request("/pilot/checkin", { method: "POST", body: JSON.stringify(payload) }),
  pilotReport: (include_comments) => request(`/pilot/report${include_comments ? "?include_comments=1" : ""}`),
  mfaVerify: (payload) => request("/auth/mfa/verify", { method: "POST", body: JSON.stringify(payload) }),
  mfaSetup: () => request("/auth/mfa/setup", { method: "POST" }),
  mfaEnable: (otp_code) => request("/auth/mfa/enable", { method: "POST", body: JSON.stringify({ otp_code }) }),
  mfaDisable: (otp_code) => request("/auth/mfa/disable", { method: "POST", body: JSON.stringify({ otp_code }) }),
  listVerticals: () => request("/verticals"),
  applyVertical: (business_type, camera_id = null) =>
    request("/verticals/apply", { method: "PUT", body: JSON.stringify({ business_type, camera_id }) }),
  verticalCatalogue: () => request("/verticals/catalogue"),
  recommendMetrics: (payload) => request("/verticals/recommend", { method: "POST", body: JSON.stringify(payload) }),
  applyLocationTemplate: (payload) => request("/verticals/location-template", { method: "POST", body: JSON.stringify(payload) }),
  securityStatus: () => request("/security/status"),
  listCustomRules: () => request("/custom-rules"),
  createCustomRule: (payload) => request("/custom-rules", { method: "POST", body: JSON.stringify(payload) }),
  deleteCustomRule: (id) => request(`/custom-rules/${id}`, { method: "DELETE" }),
  summaryReport: (period = "daily") => request(`/reports/summary?period=${period}`),
  placementCoach: (camId) => request(`/cameras/${camId}/placement-coach`, { method: "POST", body: JSON.stringify({}) }),
  rtspPresets: () => request("/cameras/rtsp-presets"),
  buildRtspPreset: (payload) =>
    request("/cameras/rtsp-presets/build", { method: "POST", body: JSON.stringify(payload) }),
  cameraStreamUrl: (camId) => request(`/cameras/${camId}/stream-url`),
  fireSmokeCheck: (camId, frame_b64 = "") =>
    request(`/cameras/${camId}/fire-smoke`, { method: "POST", body: JSON.stringify({ frame_b64 }) }),
  footfallForecast: (days = 7, siteId = null) =>
    request(`/reports/forecast?days=${days}${siteId ? `&site_id=${siteId}` : ""}`),
  crowdHeatmap: (hours = 8) =>
    request("/reports/heatmap", { method: "POST", body: JSON.stringify({ hours }) }),
  retailCommandCenter: () => request("/retail/command-center"),
  importNvrChannels: (payload) =>
    request("/cameras/nvr-import", { method: "POST", body: JSON.stringify(payload) }),
  shelfGapCheck: (camId) => request(`/cameras/${camId}/shelf-gap`, { method: "POST", body: JSON.stringify({}) }),
  importTallyXml: (xml_text) =>
    request("/pos/tally-xml", { method: "POST", body: JSON.stringify({ xml_text }) }),
  triggerPanic: (note = "Retail Panic Button Triggered") =>
    request("/panic", { method: "POST", body: JSON.stringify({ note }) }),
  cashDrawerCheck: (camId, drawer_opened, has_matching_bill) =>
    request(`/cameras/${camId}/cash-drawer-check`, { method: "POST", body: JSON.stringify({ drawer_opened, has_matching_bill }) }),
  visitorPaths: (hours = 24) => request(`/reports/visitor-paths?hours=${hours}`),
  restaurantCommandCenter: (lang = "en") => request(`/restaurant/command-center?lang=${lang}`),
  kitchenCheck: (camId, rider_wait_seconds = []) =>
    request(`/cameras/${camId}/kitchen-check`, { method: "POST", body: JSON.stringify({ rider_wait_seconds }) }),
  tableTurnaround: (camId) =>
    request(`/cameras/${camId}/table-turnaround`, { method: "POST", body: JSON.stringify({}) }),
  wasteMonitor: (camId) => request(`/cameras/${camId}/waste-monitor`, { method: "POST", body: JSON.stringify({}) }),
  packingProof: (camId, order_id, platform, items_count) =>
    request(`/cameras/${camId}/packing-proof`, { method: "POST", body: JSON.stringify({ order_id, platform, items_count }) }),
  rushHourCheck: (camId, waiting_load, active_staff) =>
    request(`/cameras/${camId}/rush-hour-check`, { method: "POST", body: JSON.stringify({ waiting_load, active_staff }) }),
  coldStorageCheck: (camId, door_open_seconds, after_hours = false) =>
    request(`/cameras/${camId}/cold-storage-check`, { method: "POST", body: JSON.stringify({ door_open_seconds, after_hours }) }),
  industrialCommandCenter: (lang = "en") => request(`/industrial/command-center?lang=${lang}`),
  industrialPpeAudit: (payload = {}) =>
    request("/industrial/ppe-audit", { method: "POST", body: JSON.stringify(payload) }),
  industrialDowntime: (payload = {}) =>
    request("/industrial/machine-downtime", { method: "POST", body: JSON.stringify(payload) }),
  industrialForklift: (payload = {}) =>
    request("/industrial/forklift-proximity", { method: "POST", body: JSON.stringify(payload) }),
  industrialDock: (payload = {}) =>
    request("/industrial/dock-detention", { method: "POST", body: JSON.stringify(payload) }),
  industrialFireExit: (payload = {}) =>
    request("/industrial/fire-exit-check", { method: "POST", body: JSON.stringify(payload) }),
  industrialSafetyAudit: () => request("/industrial/safety-audit-pack"),
  geminiAnalyzeCamera: (camera_id, question = "Analyze this live CCTV frame for people, safety, and operations.") =>
    request("/vision/gemini-analyze", { method: "POST", body: JSON.stringify({ camera_id, question }) }),
  geminiCopilot: (question, language = "en") =>
    request("/vision/gemini-copilot", { method: "POST", body: JSON.stringify({ question, language }) }),
  getRetention: () => request("/clearcam/retention-policy"),
  setRetention: (payload) => request("/clearcam/retention-policy", { method: "POST", body: JSON.stringify(payload) }),
  clearcamTimeline: (hours = 24) => request(`/clearcam/nvr-timeline?hours=${hours}`),
  clearcamEncryptionTest: () => request("/clearcam/encryption-roundtrip", { method: "POST", body: JSON.stringify({}) }),
  clearcamVlmSummarize: (event_type = "intrusion", camera_name = "Main Cam") =>
    request("/clearcam/vlm-summarize", { method: "POST", body: JSON.stringify({ event_type, camera_name }) }),
  clearcamPushTest: (title = "CamTrack AI Alert", body = "Motion detected in zone") =>
    request("/clearcam/push/test", { method: "POST", body: JSON.stringify({ title, body }) }),
  clearcamUnmannedDesk: (person_count, absent_minutes) =>
    request("/clearcam/unmanned-desk", { method: "POST", body: JSON.stringify({ person_count, absent_minutes }) }),
  clearcamStaffFilter: () => request("/clearcam/staff-filter", { method: "POST", body: JSON.stringify({}) }),
  clearcamFloorplan: () => request("/clearcam/floorplan"),
  clearcamSaveFloorplan: (payload) =>
    request("/clearcam/floorplan", { method: "POST", body: JSON.stringify(payload) }),
  clearcamCrossPath: () => request("/clearcam/cross-cam-path"),
  clearcamEmergencyShare: (camera_id, ttl_minutes = 30) =>
    request("/clearcam/emergency-share", { method: "POST", body: JSON.stringify({ camera_id, ttl_minutes }) }),
  ptaAnalyze: (payload) =>
    request("/vision/pta-analyze", { method: "POST", body: JSON.stringify(payload) }),
  listUsers: () => request("/users"),
  inviteUser: (payload) => request("/users/invite", { method: "POST", body: JSON.stringify(payload) }),
  setUserBranches: (id, siteIds) => request(`/users/${id}/branches`, { method: "PUT", body: JSON.stringify({ site_ids: siteIds }) }),
  branchSummary: (days = 1) => request(`/branches/summary?days=${days}`),
  apiAccess: () => request("/integrations"),
  createApiKey: (payload) => request("/integrations/keys", { method: "POST", body: JSON.stringify(payload) }),
  revokeApiKey: (id) => request(`/integrations/keys/${id}`, { method: "DELETE" }),
  createWebhook: (payload) => request("/integrations/webhooks", { method: "POST", body: JSON.stringify(payload) }),
  deleteWebhook: (id) => request(`/integrations/webhooks/${id}`, { method: "DELETE" }),
  testWebhook: (id) => request(`/integrations/webhooks/${id}/test`, { method: "POST" }),
  listCases: (status = "") => request(`/cases${status ? `?status=${status}` : ""}`),
  createCase: (payload) => request("/cases", { method: "POST", body: JSON.stringify(payload) }),
  updateCase: (id, payload) => request(`/cases/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),


  downloadBlob: async (path, filename) => {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) throw new Error(`Download failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  },
};
