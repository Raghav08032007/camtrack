// Easier camera connection, in the browser with a real edge-agent process and real video from the MediaMTX test
// relay on 127.0.0.1:18554 (a stand-in, not a physical camera):
//   1. A recorder of an unknown brand: ONVIF says it has 3 cameras, so all 3 are checked without typing a count.
//      The recorder is the test suite's ONVIF fake pointing at the relay. Only the network scan's answer is replaced
//      (a scan cannot see 127.0.0.1); every camera check really runs.
//   2. A wrong password on one device stops that device only; its own login is then asked for.
//   3. A pasted rtsp:// link works with the login inside it, and a wrong link is explained.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const USER = process.env.E2E_CAM_USER || "camuser";
const PASS = process.env.E2E_CAM_PASS || "C@m!pass#1";
const VIDEO = "/Streaming/Channels/101";
const ONVIF_PORT = 18990;
const procs = [];

test.afterAll(() => procs.forEach((p) => p.exitCode === null && p.kill()));

async function openMore(page) {
  if (!(await page.locator("#m-ip").isVisible())) await page.locator("summary", { hasText: "Add by IP address" }).click();
}

async function addByIp(page) {
  await page.locator("#m-ip").fill("127.0.0.1");
  await page.locator("#m-brand").selectOption("hikvision");
  await page.locator("#m-port").fill("18554");
  await page.getByRole("button", { name: "Add to list" }).first().click();
}

test("owner connects an unknown recorder, devices with different logins and a pasted link", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Easy Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("E2E Owner");
  await page.getByPlaceholder("Email").fill(`easy${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  await page.goto("/sites");
  await page.getByPlaceholder("New site name (e.g. Koramangala Branch)").fill("Easy Branch");
  await page.getByRole("button", { name: "+ Add Site" }).click();
  await expect(page.getByText("Easy Branch").first()).toBeVisible();

  await page.goto("/cameras/new");
  await page.locator("#site").selectOption({ label: "Easy Branch" });
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Show pairing code" }).click();
  const code = (await page.getByTestId("pairing-code").innerText()).trim();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-e2e-easy-"));
  procs.push(spawn(py, [path.join(root, "edge-agent", "agent.py"), "--config", path.join(dir, "config.yaml"), "--pair", code, "--server", "http://127.0.0.1:5050"],
    { cwd: path.join(root, "edge-agent"), stdio: "ignore" }));
  const recorder = spawn(py, ["-c", `
import time
from tests.fixtures.fake_devices import FakeOnvifCamera
FakeOnvifCamera(${JSON.stringify(USER)}, ${JSON.stringify(PASS)}, 18554, manufacturer="NoName", port=${ONVIF_PORT},
                recorder_paths=("${VIDEO}", "${VIDEO}", "/no/camera/here"))
print("ready", flush=True)
time.sleep(600)`], { cwd: root });
  procs.push(recorder);
  await new Promise((resolve, reject) => { recorder.stdout.once("data", resolve); recorder.once("exit", () => reject(new Error("fake recorder did not start"))); });
  await expect(page.getByTestId("agent-status")).toContainText("Box connected", { timeout: 60_000 });
  await page.getByRole("button", { name: "Next" }).click();

  // 1. The recorder found by the scan, with no camera count known
  await page.route("**/api/edge-agents/*/commands/*", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    if (body.kind === "discover" && body.status === "done") {
      body.result.devices = [{ ip: "127.0.0.1", name: "NoName recorder", brand: "", rtsp_ports: [18554], onvif_xaddrs: [`http://127.0.0.1:${ONVIF_PORT}/onvif/device_service`] }];
    }
    await route.fulfill({ response: res, json: body });
  });
  await page.getByRole("button", { name: "Scan network" }).click();
  await expect(page.getByTestId("device-list")).toContainText("NoName recorder", { timeout: 90_000 });
  await page.getByRole("button", { name: "Next" }).click();
  await page.locator("#cu").fill(USER);
  await page.locator("#cp").fill(PASS);
  await page.locator("#cs").selectOption("main");
  await page.getByRole("button", { name: "Check cameras" }).click();
  const rows = page.getByTestId("probe-results").locator("li");
  await expect(rows).toHaveCount(3, { timeout: 120_000 });
  await expect(rows.nth(1)).toContainText("Video OK", { timeout: 60_000 });
  await expect(rows.nth(0)).toContainText("Video OK");
  await expect(rows.nth(2)).toContainText("Not connected", { timeout: 60_000 }); // its stream does not exist; no other camera is shown instead
  await expect(page.getByRole("button", { name: "Check cameras" })).toBeEnabled({ timeout: 60_000 });

  // 2 and 3. Another device by IP, listed twice, and two links
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByTestId("device-list").getByRole("checkbox").uncheck();
  await openMore(page);
  await addByIp(page);
  await addByIp(page);
  await page.locator("#m-link").fill("http://not-a-camera/link");
  await page.getByTestId("add-link").click();
  await expect(page.getByRole("alert")).toContainText("not a usable link");
  await page.locator("#m-link").fill(`rtsp://${USER}:${PASS}@127.0.0.1:18554${VIDEO}`);
  await page.getByTestId("add-link").click();
  await page.locator("#m-link").fill(`rtsp://${USER}:${PASS}@127.0.0.1:18554/user=admin&password=Hidden9&channel=1`);
  await page.getByTestId("add-link").click();
  await expect(page.getByTestId("device-list").locator("li")).toHaveCount(5);
  const listText = await page.getByTestId("device-list").innerText();
  expect(listText).not.toContain(PASS);
  expect(listText).not.toContain("Hidden9");
  expect(listText).toContain("password=****&channel=1");
  await page.getByRole("button", { name: "Next" }).click();
  await page.locator("#cp").fill("definitely-wrong");
  await page.getByRole("button", { name: "Check cameras" }).click();
  await expect(rows).toHaveCount(4, { timeout: 120_000 });
  await expect(rows.nth(0)).toContainText("rejected the username or password");
  await expect(rows.nth(1)).toContainText("just refused the same login"); // not sent a second time
  await expect(rows.nth(2)).toContainText("Video OK"); // the refusal did not stop the others
  await expect(rows.nth(3)).toContainText("no video at this link", { timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Check cameras" })).toBeEnabled({ timeout: 60_000 });

  // The refused device now asks for its own login; the connected one is not checked again
  const own = page.getByTestId("device-logins").locator("li").first();
  await expect(own.getByRole("checkbox")).toBeChecked();
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const axe = await new AxeBuilder({ page }).include("main").analyze();
    expect(axe.violations.filter((v) => ["serious", "critical"].includes(v.impact)).map((v) => `${v.id}: ${v.nodes[0].target}`)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.screenshot({ path: "test-results/phase14-logins.png", fullPage: true });
  await own.locator("input[type=password]").fill(PASS);
  let probes = 0;
  page.on("request", (r) => { if (r.method() === "POST" && /\/commands$/.test(r.url())) probes += 1; });
  await page.getByRole("button", { name: "Check cameras" }).click();
  await expect(rows.nth(0)).toContainText("Video OK", { timeout: 60_000 });
  await expect(rows).toHaveCount(4, { timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Check cameras" })).toBeEnabled({ timeout: 60_000 });
  expect(probes).toBe(3); // the refused device, its duplicate and the wrong link; not the link that already works
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.locator("main").getByRole("textbox")).toHaveCount(2);
  await page.getByRole("button", { name: "Add cameras" }).click();
  await expect(page.getByText("Cameras added")).toBeVisible({ timeout: 30_000 });
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const listed = async () => {
    const j = await (await page.request.get("/api/cameras", { headers })).json();
    return Array.isArray(j) ? j : j.cameras || j.items || [];
  };
  expect(JSON.stringify(await listed())).not.toContain(PASS);
  await expect.poll(async () => (await listed()).filter((c) => c.status === "online").length, { timeout: 120_000, intervals: [3000] }).toBe(2);
});
