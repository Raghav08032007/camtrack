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

async function request(path, options = {}) {
  const token = getToken();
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
    } else {
      clearTokens();
    }
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || data.fix_message || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  register: (payload) => request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) => request("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request("/auth/me"),
  featureRegistry: () => request("/features/registry"),
  dashboard: () => request("/dashboard"),
  operationalSummary: (cameraId) => request(`/operational/summary?camera_id=${cameraId}`),
  operationalCorrelation: (cameraId, hours = 24) => request(`/operational/correlation?camera_id=${cameraId}&hours=${hours}`),
  importDeliveredOrders: (payload) => request("/operational/orders/import", {method: "POST", body: JSON.stringify(payload)}),
  operationalRules: () => request("/operational/rules"),
  operationalRuleTuning: (cameraId) => request(`/operational/rules/tuning${cameraId ? `?camera_id=${cameraId}` : ""}`),
  proposeOperationalRule: (requirement) => request("/operational/rules/propose", {method: "POST", body: JSON.stringify({ requirement })}),
  createOperationalRule: (payload) => request("/operational/rules", {method: "POST", body: JSON.stringify(payload)}),
  deleteOperationalRule: (id) => request(`/operational/rules/${id}`, {method: "DELETE"}),
  signageTemplate: () => request("/org/signage-template"),
  searchEvents: (q) => request(`/events/search?q=${encodeURIComponent(q)}`),
  listSites: () => request("/sites"),
  createSite: (payload) => request("/sites", { method: "POST", body: JSON.stringify(payload) }),
  deleteSite: (id) => request(`/sites/${id}`, { method: "DELETE" }),
  listCameras: () => request("/cameras"),
  getCamera: (id) => request(`/cameras/${id}`),
  createCamera: (payload) => request("/cameras", { method: "POST", body: JSON.stringify(payload) }),
  deleteCamera: (id) => request(`/cameras/${id}`, { method: "DELETE" }),
  testRawUrl: (rtsp_url) => request("/cameras/test-url", { method: "POST", body: JSON.stringify({ rtsp_url }) }),
  testCamera: (id) => request(`/cameras/${id}/test`, { method: "POST" }),
  createZone: (camId, payload) => request(`/cameras/${camId}/zones`, { method: "POST", body: JSON.stringify(payload) }),
  deleteZone: (zoneId) => request(`/zones/${zoneId}`, { method: "DELETE" }),
  listEvents: (params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return request(`/events${q ? `?${q}` : ""}`);
  },
  feedbackEvent: (id, feedback) =>
    request(`/events/${id}/feedback`, { method: "PATCH", body: JSON.stringify({ feedback }) }),
  listAgents: () => request("/edge-agents"),
  createAgent: (payload) => request("/edge-agents", { method: "POST", body: JSON.stringify(payload) }),
  deleteAgent: (id) => request(`/edge-agents/${id}`, { method: "DELETE" }),
  getAlertSettings: () => request("/settings/alerts"),
  saveAlertSettings: (payload) => request("/settings/alerts", { method: "PUT", body: JSON.stringify(payload) }),
  testTelegramAlert: () => request("/settings/alerts/test-telegram", { method: "POST", body: JSON.stringify({}) }),
  subscribeWebPush: (payload) => request("/settings/alerts/web-push", { method: "POST", body: JSON.stringify(payload) }),
  unsubscribeWebPush: () => request("/settings/alerts/web-push", { method: "DELETE" }),
  integrationsStatus: () => request("/integrations/status"),
  listModules: () => request("/modules"),
  dailyReport: () => request("/reports/daily"),
  leakageScore: () => request("/reports/leakage-score"),
  askCopilot: (question, use_ollama = false) =>
    request("/copilot/ask", { method: "POST", body: JSON.stringify({ question, use_ollama }) }),
  learningPrecision: () => request("/learning/precision"),
  queueCheck: (camId, simulate_queue = true) =>
    request(`/cameras/${camId}/queue-check`, { method: "POST", body: JSON.stringify({ simulate_queue }) }),
  safetyCheck: (camId, simulate_safety = true, missing_ppe = true) =>
    request(`/cameras/${camId}/safety-check`, {
      method: "POST",
      body: JSON.stringify({ simulate_safety, missing_ppe }),
    }),
  alprOcr: (payload) => request("/tools/alpr-ocr", { method: "POST", body: JSON.stringify(payload) }),
  onvifDiscover: (timeout_seconds = 1.5) =>
    request("/cameras/onvif-discover", { method: "POST", body: JSON.stringify({ timeout_seconds }) }),
  importPosCsv: (csv_text, site_id = null) =>
    request("/pos/import", { method: "POST", body: JSON.stringify({ csv_text, site_id }) }),
  listPosExceptions: () => request("/pos/exceptions"),
  runSpotCheck: (payload) => request("/spot-checks/run", { method: "POST", body: JSON.stringify(payload) }),
  listSpotChecks: () => request("/spot-checks"),
  siteBenchmarks: () => request("/benchmarks/sites"),
  createInstallerQr: (installer_name, base_url) =>
    request("/installer/qr", { method: "POST", body: JSON.stringify({ installer_name, base_url }) }),
  listInstallerTokens: () => request("/installer/tokens"),
  whatsappPreview: (lang = "en") => request(`/reports/whatsapp-preview?lang=${lang}`),
  publicPricing: () => request("/public/pricing"),
  dpdpPack: () => request("/compliance/dpdp-pack"),
  createBillingOrder: (plan_id, cameras) =>
    request("/billing/create-order", { method: "POST", body: JSON.stringify({ plan_id, cameras }) }),
  listVerticals: () => request("/verticals"),
  applyVertical: (business_type, camera_id = null) =>
    request("/verticals/apply", { method: "PUT", body: JSON.stringify({ business_type, camera_id }) }),
  securityStatus: () => request("/security/status"),
  listCustomRules: () => request("/custom-rules"),
  createCustomRule: (payload) => request("/custom-rules", { method: "POST", body: JSON.stringify(payload) }),
  deleteCustomRule: (id) => request(`/custom-rules/${id}`, { method: "DELETE" }),
  summaryReport: (period = "daily") => request(`/reports/summary?period=${period}`),
  placementCoach: (camId, simulate_sample = false) =>
    request(`/cameras/${camId}/placement-coach`, { method: "POST", body: JSON.stringify({ simulate_sample }) }),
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
  concealmentCheck: (camId, simulate_concealment = true) =>
    request(`/cameras/${camId}/concealment-check`, { method: "POST", body: JSON.stringify({ simulate_concealment }) }),
  shelfGapCheck: (camId, simulate_empty_shelf = true) =>
    request(`/cameras/${camId}/shelf-gap`, { method: "POST", body: JSON.stringify({ simulate_empty_shelf }) }),
  importTallyXml: (xml_text) =>
    request("/pos/tally-xml", { method: "POST", body: JSON.stringify({ xml_text }) }),
  triggerPanic: (note = "Retail Panic Button Triggered") =>
    request("/panic", { method: "POST", body: JSON.stringify({ note }) }),
  cashDrawerCheck: (camId, drawer_opened = true, has_matching_bill = false) =>
    request(`/cameras/${camId}/cash-drawer-check`, { method: "POST", body: JSON.stringify({ drawer_opened, has_matching_bill }) }),
  visitorPaths: (hours = 24) => request(`/reports/visitor-paths?hours=${hours}`),
  retailWhatsappCard: (lang = "en") => request(`/retail/whatsapp-pnl-card?lang=${lang}`),
  restaurantCommandCenter: (lang = "en") => request(`/restaurant/command-center?lang=${lang}`),
  kitchenCheck: (camId, simulate_kitchen = true) =>
    request(`/cameras/${camId}/kitchen-check`, { method: "POST", body: JSON.stringify({ simulate_kitchen }) }),
  tableTurnaround: (camId) =>
    request(`/cameras/${camId}/table-turnaround`, { method: "POST", body: JSON.stringify({}) }),
  wasteMonitor: (camId, simulate_overflow = true) =>
    request(`/cameras/${camId}/waste-monitor`, { method: "POST", body: JSON.stringify({ simulate_overflow }) }),
  packingProof: (camId, order_id, platform = "Swiggy", items_count = 3) =>
    request(`/cameras/${camId}/packing-proof`, { method: "POST", body: JSON.stringify({ order_id, platform, items_count }) }),
  rushHourCheck: (camId, waiting_load = 10, active_staff = 2) =>
    request(`/cameras/${camId}/rush-hour-check`, { method: "POST", body: JSON.stringify({ waiting_load, active_staff }) }),
  coldStorageCheck: (camId, door_open_seconds = 150, after_hours = false) =>
    request(`/cameras/${camId}/cold-storage-check`, { method: "POST", body: JSON.stringify({ door_open_seconds, after_hours }) }),
  fssaiAudit: () => request("/restaurant/fssai-audit"),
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
  servicesCommandCenter: (sector = "clinic", lang = "en") =>
    request(`/services/command-center?sector=${sector}&lang=${lang}`),
  servicesClinicCheck: (payload = {}) =>
    request("/services/clinic/wait-check", { method: "POST", body: JSON.stringify(payload) }),
  servicesSchoolCheck: (payload = {}) =>
    request("/services/school/curfew-check", { method: "POST", body: JSON.stringify(payload) }),
  servicesSocietyCheck: (payload = {}) =>
    request("/services/society/gate-tailgating", { method: "POST", body: JSON.stringify(payload) }),
  servicesPetrolCheck: (payload = {}) =>
    request("/services/petrol/forecourt-check", { method: "POST", body: JSON.stringify(payload) }),
  servicesSalonEmptyMap: (payload = {}) =>
    request("/services/salon/empty-hour-map", { method: "POST", body: JSON.stringify(payload) }),
  servicesHotelCheck: (payload = {}) =>
    request("/services/hotel/lobby-check", { method: "POST", body: JSON.stringify(payload) }),
  farmingCommandCenter: (lang = "en") => request(`/farming40/command-center?lang=${lang}`),
  farmingAction: (path, payload = {}) =>
    request(`/farming40/${path}`, { method: "POST", body: JSON.stringify(payload) }),
  farmingHighlights: () => request("/farming40/summary/highlights"),
  farmingCall: (path, payload = null) =>
    payload === null
      ? request(`/farming40/${path}`)
      : request(`/farming40/${path}`, { method: "POST", body: JSON.stringify(payload) }),
  geminiAnalyzeCamera: (camera_id, question = "Analyze this live CCTV frame for people, safety, and operations.") =>
    request("/vision/gemini-analyze", { method: "POST", body: JSON.stringify({ camera_id, question }) }),
  geminiCopilot: (question, language = "en") =>
    request("/vision/gemini-copilot", { method: "POST", body: JSON.stringify({ question, language }) }),
  clearcamTimeline: (hours = 24) => request(`/clearcam/nvr-timeline?hours=${hours}`),
  clearcamVisualSearch: (query, image_base64 = null) =>
    request("/clearcam/visual-search", { method: "POST", body: JSON.stringify({ query, image_base64 }) }),
  clearcamE2eeTest: () => request("/clearcam/e2ee-clip-roundtrip", { method: "POST", body: JSON.stringify({}) }),
  clearcamVlmSummarize: (event_type = "intrusion", camera_name = "Main Cam") =>
    request("/clearcam/vlm-summarize", { method: "POST", body: JSON.stringify({ event_type, camera_name }) }),
  clearcamPushTest: (title = "CamTrack AI Alert", body = "Motion detected in zone") =>
    request("/clearcam/push/test", { method: "POST", body: JSON.stringify({ title, body }) }),
  clearcamUnmannedDesk: (person_count = 0, absent_minutes = 12) =>
    request("/clearcam/unmanned-desk", { method: "POST", body: JSON.stringify({ person_count, absent_minutes }) }),
  clearcamStaffFilter: () => request("/clearcam/staff-filter", { method: "POST", body: JSON.stringify({}) }),
  clearcamFloorplan: () => request("/clearcam/floorplan"),
  clearcamSaveFloorplan: (payload) =>
    request("/clearcam/floorplan", { method: "POST", body: JSON.stringify(payload) }),
  clearcamCrossPath: () => request("/clearcam/cross-cam-path"),
  clearcamEmergencyShare: (camera_id = 1, ttl_minutes = 30) =>
    request("/clearcam/emergency-share", { method: "POST", body: JSON.stringify({ camera_id, ttl_minutes }) }),
  ptaAnalyze: (payload) =>
    request("/vision/pta-analyze", { method: "POST", body: JSON.stringify(payload) }),
  repoMap: () => request("/vision/repo-map"),
  listUsers: () => request("/users"),
  inviteUser: (payload) => request("/users/invite", { method: "POST", body: JSON.stringify(payload) }),
  listCases: (status = "") => request(`/cases${status ? `?status=${status}` : ""}`),
  createCase: (payload) => request("/cases", { method: "POST", body: JSON.stringify(payload) }),
  updateCase: (id, payload) => request(`/cases/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  // Vertical AI
  get: (path) => fetch(`${API_BASE.replace(/\/api$/, "")}${path}`, { headers: { Authorization: `Bearer ${getToken()}`, "Content-Type": "application/json" } }),
  post: (path, body) => fetch(`${API_BASE.replace(/\/api$/, "")}${path}`, { method: "POST", headers: { Authorization: `Bearer ${getToken()}`, "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  verticalModels:    () => request("/verticals/models"),
  verticalDashboard: () => request("/verticals/dashboard"),
  verticalSchemas:   () => request("/verticals/schema"),
  trainVertical:     (v, body) => request(`/verticals/train/${v}`, { method: "POST", body: JSON.stringify(body) }),
  trainAllVerticals: (body) => request("/verticals/train-all", { method: "POST", body: JSON.stringify(body) }),
  inferVertical:     (v, body) => request(`/verticals/infer/${v}`, { method: "POST", body: JSON.stringify(body) }),
  inferAllVerticals: (body) => request("/verticals/infer-all", { method: "POST", body: JSON.stringify(body) }),
  marketTiers:       () => request("/verticals/market/tiers"),
  marketGtm:         (v) => request(`/verticals/market/gtm/${v}`),
  marketGtmAll:      () => request("/verticals/market/gtm-all"),
  marketPlan:        () => request("/verticals/market/plan"),
  generateDataset:   (v, n) => request(`/verticals/dataset/generate/${v}`, { method: "POST", body: JSON.stringify({ n_samples: n }) }),

  // Pain Points Intelligence
  painPointsDashboard:  () => request("/pain-points/dashboard"),
  painPointsSummary:    () => request("/pain-points/summary"),
  painPointsByVertical: (v) => request(`/pain-points/vertical/${v}`),
  painPointDetail:      (id) => request(`/pain-points/detail/${id}`),
  painRoi:              (v, cameras, revenue) => request(`/pain-points/roi/${v}?cameras=${cameras}&revenue=${revenue}`),
  painRoiAll:           () => request("/pain-points/roi/all"),
  painCrossVertical:    () => request("/pain-points/cross-vertical"),
  painCritical:         () => request("/pain-points/critical"),

  // Worker Efficiency & Prompt Monitor
  efficiencyDashboard:       (n = 10) => request(`/efficiency/dashboard?n_workers=${n}`),
  efficiencyShiftReport:     (v, body) => request(`/efficiency/shift/${v}`, { method: "POST", body: JSON.stringify(body) }),
  efficiencyEvaluatePrompt:  (v, body) => request(`/efficiency/prompt/evaluate/${v}`, { method: "POST", body: JSON.stringify(body) }),
  efficiencyAddPrompt:       (body) => request("/efficiency/prompt/add", { method: "POST", body: JSON.stringify(body) }),
  efficiencyRemovePrompt:    (id) => request(`/efficiency/prompt/${id}`, { method: "DELETE" }),

  // Owner Prompt Watch & Activity Reporting
  ownerWatchList:     (v = "") => request(`/owner-watch/watches${v ? `?vertical=${v}` : ""}`),
  ownerWatchCreate:   (body) => request("/owner-watch/watches", { method: "POST", body: JSON.stringify(body) }),
  ownerWatchAnalyze:  (body) => request("/owner-watch/analyze", { method: "POST", body: JSON.stringify(body) }),
  ownerWatchNotes:    (v = "") => request(`/owner-watch/notes${v ? `?vertical=${v}` : ""}`),
  ownerWatchAck:      (id) => request(`/owner-watch/notes/${id}/ack`, { method: "POST" }),
  ownerWatchDigest:   (v = "", lang = "en") => request(`/owner-watch/digest?language=${lang}${v ? `&vertical=${v}` : ""}`),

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
