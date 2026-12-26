// Phase 11: CamTrack Box, from first start to a camera online, timed. The box software (edge-agent/box_setup.py) is
// started as a fresh process with no pairing; the installer pairs it from a phone-sized browser on the box's page
// with the setup PIN and the app's code; the box then runs the agent, which connects the test camera relay
// (MediaMTX on 127.0.0.1:18554, a stand-in for a real camera). This runs on this PC, not on box hardware.
// Also measures live-view data per minute with and without "Save mobile data" on that stream.
import { expect, test } from "@playwright/test";
import { execSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const BOX = "http://127.0.0.1:8094";
const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const RELAY_USER = process.env.E2E_CAM_USER || "camuser";
const RELAY_PASS = process.env.E2E_CAM_PASS || "C@m!pass#1";
const PIN = "52093716";

let box;
let boxLog = "";

test.afterAll(async () => {
  if (box && box.exitCode === null) {
    // The box runs the agent as a child process: end the whole tree.
    if (process.platform === "win32") execSync(`taskkill /pid ${box.pid} /T /F`, { stdio: "ignore" });
    else box.kill();
  }
});

async function measure(page, seconds) {
  let bytes = 0, frames = 0;
  const onResp = async (r) => {
    if (!/\/live\/frame/.test(r.url()) || r.status() !== 200) return;
    try { bytes += (await r.body()).length; frames += 1; } catch { /* page moved on */ }
  };
  page.on("response", onResp);
  await page.waitForTimeout(seconds * 1000);
  page.off("response", onResp);
  return { bytes, frames, perMinMB: (bytes / seconds * 60) / 1e6, fps: frames / seconds };
}

test("a fresh box is paired from a phone and brings a camera online; live data use is measured", async ({ page, request }) => {
  test.setTimeout(300_000);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-e2e-box-"));
  fs.writeFileSync(path.join(dir, "box-pin"), PIN);
  fs.writeFileSync(path.join(dir, "config.yaml"), JSON.stringify({   // what box/install.sh writes, with quick timers
    agent_name: "CamTrack Box", heartbeat_interval_seconds: 5, config_refresh_seconds: 5, command_poll_seconds: 1,
    queue_db_path: path.join(dir, "edge_queue.db"),
    detector: { type: "onnx", onnx_model_path: path.join(root, "edge-agent", "models", "yolox_nano.onnx"), confidence_threshold: 0.45 },
  }));

  const t0 = Date.now();
  box = spawn(py, [path.join(root, "edge-agent", "box_setup.py"), "--config", path.join(dir, "config.yaml"), "--pin-file",
    path.join(dir, "box-pin"), "--server", API, "--allow-http", "--run-agent", "--host", "127.0.0.1", "--port", "8094"], {
    cwd: path.join(root, "edge-agent"), env: { ...process.env, PYTHONUNBUFFERED: "1" } });
  box.stdout.on("data", (d) => (boxLog += d));
  box.stderr.on("data", (d) => (boxLog += d));
  await expect.poll(async () => (await request.get(`${BOX}/status.json`).catch(() => null))?.status() ?? 0,
    { timeout: 30_000 }).toBe(200);
  const tPage = Date.now();

  // The owner has an account and asks the app for a pairing code.
  const id = Date.now();
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Box Shop ${id}`, name: "Owner",
    email: `box-${id}@example.com`, password: "Sup3r-secret-pass!" } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = (await (await request.get(`${API}/api/sites`, { headers: auth })).json()).sites[0];
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();

  // The installer, on a phone, opens the box page and pairs it.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(BOX);
  await expect(page.getByTestId("box-status")).toContainText("Not paired yet");
  await page.getByLabel("Setup PIN (on the box label)").fill("11111111");
  await page.getByLabel("Pairing code from the app").fill(code);
  await page.getByRole("button", { name: "Pair this box" }).click();
  await expect(page.getByTestId("box-message")).toContainText("Wrong PIN. 4 tries left.");
  await page.getByLabel("Setup PIN (on the box label)").fill(PIN);
  await page.getByLabel("Pairing code from the app").fill(code);
  await page.getByRole("button", { name: "Pair this box" }).click();
  await expect(page.getByTestId("box-message")).toContainText("Paired.");
  const tPaired = Date.now();
  const html = await page.content();
  const cfg = fs.readFileSync(path.join(dir, "config.yaml"), "utf8");
  const apiKey = (cfg.match(/api_key:\s*'?([^'\n]+)'?/) || [])[1];
  expect(apiKey).toBeTruthy();
  expect(html).not.toContain(apiKey);
  expect(html).not.toContain(PIN);

  // The box's agent connects; the owner adds the camera in the app; the box brings it online.
  await expect.poll(async () => {
    const { edge_agents: agents } = await (await request.get(`${API}/api/edge-agents`, { headers: auth })).json();
    return agents.some((a) => a.online);
  }, { timeout: 90_000, message: "the box's agent should send a heartbeat" }).toBe(true);
  const tAgent = Date.now();
  const url = `rtsp://${encodeURIComponent(RELAY_USER)}:${encodeURIComponent(RELAY_PASS)}@127.0.0.1:18554/Streaming/Channels/101`;
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Box camera", rtsp_url: url, site_id: site.id } })).json();
  await expect.poll(async () => (await (await request.get(`${API}/api/cameras/${cam.id}`, { headers: auth })).json()).status,
    { timeout: 90_000, message: "the box should report the camera online" }).toBe("online");
  const tOnline = Date.now();
  const s = (a, b) => ((b - a) / 1000).toFixed(1);
  console.log(`MEASURED box: process start -> page up ${s(t0, tPage)} s; paired ${s(t0, tPaired)} s; agent online ${s(t0, tAgent)} s; ` +
    `camera added -> online ${s(tAgent, tOnline)} s; start -> camera online ${s(t0, tOnline)} s (machine time; a person adds typing time)`);
  expect(boxLog).not.toContain(RELAY_PASS);

  // Live view on a phone: data per minute, normal and with "Save mobile data".
  await page.goto("/login");
  await page.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); localStorage.setItem("ct_data_saver", "0"); }, reg.access_token);
  await page.goto("/live");
  await page.getByRole("button", { name: /Watch: Box camera/ }).click();
  await expect(page.getByTestId("live-badge")).toContainText("LIVE", { timeout: 30_000 });
  const normal = await measure(page, 20);
  await page.getByLabel(/Save mobile data/).check();
  await expect(page.getByTestId("live-view")).toHaveAttribute("data-saver", "on");
  await expect(page.getByTestId("live-badge")).toContainText("LIVE", { timeout: 30_000 });
  await page.waitForTimeout(2000);
  const saver = await measure(page, 20);
  const fmt = (m) => `${m.frames} frames, ${(m.bytes / 1e6).toFixed(2)} MB in 20 s = ${m.perMinMB.toFixed(2)} MB/min (${(m.perMinMB * 60).toFixed(0)} MB/hour), ${m.fps.toFixed(2)} frames/s`;
  console.log(`MEASURED live data on the test stream, normal: ${fmt(normal)}`);
  console.log(`MEASURED live data on the test stream, data saver: ${fmt(saver)}`);
  expect(normal.frames).toBeGreaterThan(0);
  expect(saver.frames).toBeGreaterThan(0);
  expect(saver.perMinMB).toBeLessThan(normal.perMinMB / 3);
  test.info().annotations.push({ type: "box", description: `start->online ${s(t0, tOnline)} s` });
});
