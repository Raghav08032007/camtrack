// Phase 3 live view and on-site recording, end to end with a real edge-agent process:
// the owner opens live view (frames relayed by the agent), turns recording on, sees the recorded stretch on the
// day timeline and plays it back (the agent uploads the asked-for segments on request).
// The "camera" is the MediaMTX test relay (scripts/phase1/mediamtx_auth.yml) on 127.0.0.1:18554 looping a
// sample video — a stand-in, not a physical camera. Its credentials are test-only.
// Timings are printed as "MEASURED ..." lines; they come from this laptop and the local relay.
import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const RELAY_USER = process.env.E2E_CAM_USER || "camuser";
const RELAY_PASS = process.env.E2E_CAM_PASS || "C@m!pass#1";

let agent;
let agentLog = "";

test.afterAll(async () => {
  if (agent && agent.exitCode === null) agent.kill();
});

test("owner watches live, turns recording on and plays the recording back from the timeline", async ({ page, request }, testInfo) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Live Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("Live Owner");
  await page.getByPlaceholder("Email").fill(`live${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const auth = { Authorization: `Bearer ${token}` };

  // The owner decides how long recordings are kept and how much of the shop PC's disk they may use.
  await page.goto("/settings");
  const recSettings = page.getByRole("form", { name: "Recordings" });
  await recSettings.getByLabel("Keep recordings for (days)").fill("3");
  await recSettings.getByLabel("Use at most (GB of the shop PC's disk)").fill("2");
  await recSettings.getByRole("button", { name: "Save" }).click();
  await expect(recSettings.getByRole("status")).toContainText("kept 3 days and use at most 2 GB");
  expect(await (await request.get(`${API}/api/clearcam/retention-policy`, { headers: auth })).json())
    .toMatchObject({ retention_days: 3, max_storage_gb: 2 });

  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Live Branch" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();

  // A real agent with short recording segments and quick reports, so the test does not wait minutes.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-e2e-rec-"));
  fs.writeFileSync(path.join(dir, "config.yaml"), JSON.stringify({
    heartbeat_interval_seconds: 5,
    recording: { dir: path.join(dir, "recordings"), fps: 5, segment_seconds: 6, report_seconds: 5, max_width: 640, min_free_gb: 0.5 },
  }));
  agent = spawn(py, [path.join(root, "edge-agent", "agent.py"), "--config", path.join(dir, "config.yaml"), "--pair", code, "--server", API], {
    cwd: path.join(root, "edge-agent"), env: { ...process.env, PYTHONUNBUFFERED: "1" } });
  agent.stdout.on("data", (d) => (agentLog += d));
  agent.stderr.on("data", (d) => (agentLog += d));

  try {
    await expect.poll(async () => {
      const { edge_agents: agents } = await (await request.get(`${API}/api/edge-agents`, { headers: auth })).json();
      return agents.some((a) => a.online);
    }, { timeout: 60_000, message: "the agent should pair and send a heartbeat" }).toBe(true);

    // A camera typed in by URL at the agent's site: the site's agent runs it.
    const url = `rtsp://${encodeURIComponent(RELAY_USER)}:${encodeURIComponent(RELAY_PASS)}@127.0.0.1:18554/Streaming/Channels/101`;
    const camRes = await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Till camera", rtsp_url: url, site_id: site.id } });
    expect(camRes.status()).toBe(201);
    const cam = await camRes.json();
    const t0 = Date.now();
    await expect.poll(async () => (await (await request.get(`${API}/api/cameras/${cam.id}`, { headers: auth })).json()).status,
      { timeout: 60_000, message: "the agent should pick the camera up and report it online" }).toBe("online");
    console.log(`MEASURED camera added -> reported online: ${((Date.now() - t0) / 1000).toFixed(1)} s`);

    // Live view: frames come through the agent (the browser never talks to the camera).
    await page.goto("/sites");
    const card = page.getByTestId(`camera-card-${cam.id}`);
    const t1 = Date.now();
    const marks = [];
    page.on("response", (r) => { if (/\/live\/(start|frame)|stream-url/.test(r.url())) marks.push(`${Date.now() - t1}ms ${r.status()} ${r.url().replace(/^.*\/api/, "")}`); });
    await card.getByRole("button", { name: "Live", exact: true }).click();
    await expect(page.getByTestId("live-badge")).toContainText("LIVE", { timeout: 30_000 });
    const firstPicture = (Date.now() - t1) / 1000;
    console.log(`MEASURED Live clicked -> first picture: ${firstPicture.toFixed(1)} s`);
    if (firstPicture > 4) console.log(`SLOW START TRACE ${marks.slice(0, 12).join(" | ")}`);
    await expect(page.getByTestId("live-view")).toHaveAttribute("data-source", "agent");
    const frame = page.getByTestId("live-frame");
    await expect.poll(() => frame.evaluate((img) => img.naturalWidth), { timeout: 10_000 }).toBeGreaterThan(0);
    const first = await frame.getAttribute("src");
    await expect.poll(() => frame.getAttribute("src"), { timeout: 10_000, message: "the picture should keep updating" }).not.toBe(first);

    // Recording on: the agent starts writing segments and reports what it has.
    const t2 = Date.now();
    await card.getByRole("button", { name: "Record", exact: true }).click();
    await expect(card.getByRole("button", { name: "● Recording" })).toHaveAttribute("aria-pressed", "true");
    const dayStart = new Date(); dayStart.setHours(0, 0, 0, 0);
    const dayEnd = new Date(dayStart); dayEnd.setDate(dayEnd.getDate() + 1);
    const timelineUrl = `${API}/api/events/timeline?start=${encodeURIComponent(dayStart.toISOString())}&end=${encodeURIComponent(dayEnd.toISOString())}&camera_id=${cam.id}`;
    await expect.poll(async () => {
      const body = await (await request.get(timelineUrl, { headers: auth })).json();
      return (body.cameras?.[0]?.recording?.ranges || []).length;
    }, { timeout: 90_000, message: "a recorded stretch should be reported" }).toBeGreaterThan(0);
    console.log(`MEASURED Record clicked -> first recorded stretch on the server: ${((Date.now() - t2) / 1000).toFixed(1)} s`);

    // Play it back from the timeline.
    await page.goto("/events");
    await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Timeline" }).click();
    const range = page.getByTestId(`timeline-row-${cam.id}`).getByTestId("recorded-range").first();
    await range.focus();
    const t3 = Date.now();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Recorded footage" });
    await expect(dialog.getByRole("status")).toContainText("Asking the shop's CamTrack box");
    const video = dialog.getByTestId("footage-video");
    await expect(video).toBeVisible({ timeout: 60_000 });
    await expect.poll(() => video.evaluate((v) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(2);
    console.log(`MEASURED footage asked -> playing: ${((Date.now() - t3) / 1000).toFixed(1)} s`);
    const [err, width] = await video.evaluate((v) => [v.error, v.videoWidth]);
    expect(err).toBeNull();
    expect(width).toBeGreaterThan(0);
    expect(width).toBeLessThanOrEqual(640);
    await expect(dialog.getByRole("alert")).toHaveCount(0);
  } finally {
    await testInfo.attach("agent-log", { body: agentLog, contentType: "text/plain" });
  }
});
