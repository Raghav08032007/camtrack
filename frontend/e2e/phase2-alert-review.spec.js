// Phase 2 live-run chain, in a real browser: alerts from the edge agent reach the Events screen, the owner rates
// them 👍/👎 there, and the live-run accuracy report counts exactly those ratings (plus the latency stamps).
// This is how the 24-hour live run is measured; the alerts here are posted by the test, not detected from video.
import { test, expect } from "@playwright/test";

const API = "http://127.0.0.1:5050";

test("alerts rated on the Events screen are what the live-run report counts", async ({ page, request }) => {
  const stamp = Date.now();
  const startedAt = new Date(Date.now() - 60_000).toISOString();

  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Review Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("Review Owner");
  await page.getByPlaceholder("Email").fill(`review${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const auth = { Authorization: `Bearer ${token}` };

  // a site, a paired agent and a camera on it
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Review Branch" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Review PC" } })).json();
  const agent = { "X-API-Key": paired.api_key };
  const camRes = await request.post(`${API}/api/cameras`, { headers: auth,
    data: { name: "Back door", rtsp_url: "rtsp://192.168.1.64:554/Streaming/Channels/101", site_id: site.id } });
  expect(camRes.status()).toBe(201);
  const cam = await camRes.json();

  // three alerts arrive from the agent, observed two seconds before they are sent
  for (const [type, severity] of [["intrusion", "high"], ["intrusion", "high"], ["loitering", "medium"]]) {
    const res = await request.post(`${API}/api/edge/events`, { headers: agent, data: {
      camera_id: cam.id, type, severity, occurred_at: new Date(Date.now() - 2000).toISOString(),
      meta_json: { latency: { process_ms: 40 } } } });
    expect(res.status()).toBe(201);
  }

  // the owner rates two of them on the Events screen
  await page.goto("/events");
  await expect(page.getByRole("button", { name: "Correct alert" })).toHaveCount(3);
  const rated = (want) => page.waitForResponse((r) => r.url().includes("/feedback") && r.request().method() === "PATCH" && r.ok()
    && r.request().postDataJSON().feedback === want);
  await Promise.all([rated("up"), page.getByRole("button", { name: "Correct alert" }).nth(0).click()]);
  await expect(page.getByRole("button", { name: "Correct alert" }).nth(0)).toHaveAttribute("aria-pressed", "true");
  await Promise.all([rated("down"), page.getByRole("button", { name: "False alarm" }).nth(1).click()]);
  await expect(page.getByRole("button", { name: "False alarm" }).nth(1)).toHaveAttribute("aria-pressed", "true");

  // the live-run report counts exactly those ratings
  const report = await (await request.get(`${API}/api/accuracy/live-run?start=${encodeURIComponent(startedAt)}`, { headers: auth })).json();
  const row = report.cameras.find((c) => c.camera_id === cam.id);
  expect([row.alerts, row.rated_correct, row.rated_wrong, row.unrated]).toEqual([3, 1, 1, 1]);
  expect(row.precision).toBe(0.5);
  expect(row.gate_ready).toBe(false);                       // minutes of data, not 24 hours
  expect(report.latency.upload_delay_s.n).toBe(3);          // stamped by the server on arrival
  expect(report.latency.upload_delay_s.p50).toBeGreaterThanOrEqual(2);
  expect(report.latency.process_ms).toEqual({ n: 3, p50: 40, p95: 40 });
});
