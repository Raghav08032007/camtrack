// An old DVR over HDMI, in the browser: one simulated capture stick showing a 2x2 screen (tests/fixtures/fake_usb.py)
// read by a real edge-agent process. Four parts are checked, the blank one is left out, the owner leaves one more out,
// and two cameras run at the same time from the one stick, each with its own picture in Live.
import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
let agent;
test.afterAll(() => agent && agent.exitCode === null && agent.kill());

test("owner adds the cameras of an old DVR from its HDMI screen", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Screen Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("E2E Owner");
  await page.getByPlaceholder("Email").fill(`screen${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  await page.goto("/sites");
  await page.getByPlaceholder("New site name (e.g. Koramangala Branch)").fill("Screen Branch");
  await page.getByRole("button", { name: "+ Add Site" }).click();
  await expect(page.getByText("Screen Branch").first()).toBeVisible();

  await page.goto("/cameras/new");
  await page.locator("#site").selectOption({ label: "Screen Branch" });
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Show pairing code" }).click();
  const code = (await page.getByTestId("pairing-code").innerText()).trim();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-e2e-screen-"));
  const args = ["agent.py", "--config", path.join(dir, "config.yaml"), "--pair", code, "--server", "http://127.0.0.1:5050"];
  agent = spawn(py, ["-c", `
import sys
sys.path[:0] = [${JSON.stringify(root)}, ${JSON.stringify(path.join(root, "edge-agent"))}]
from edge_core import usb_camera
from tests.fixtures.fake_usb import FakeStick
usb_camera._open_device = FakeStick
sys.argv = ${JSON.stringify(args)}
import agent
agent.main()`], { cwd: path.join(root, "edge-agent"), stdio: "ignore" });
  await expect(page.getByTestId("agent-status")).toContainText("Box connected", { timeout: 60_000 });
  await page.getByRole("button", { name: "Next" }).click();

  await page.locator("summary", { hasText: "Add by IP address" }).click();
  await page.locator("#usb").fill("0");
  await page.locator("#usb-grid").selectOption("2");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByTestId("add-usb").click();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.locator("#cp")).toHaveCount(0); // a USB device has no login
  await expect(page.getByText("No login is needed")).toBeVisible();
  await page.getByRole("button", { name: "Check cameras" }).click();
  const rows = page.getByTestId("probe-results").locator("li");
  await expect(rows).toHaveCount(4, { timeout: 90_000 });
  await expect(rows.nth(3)).toContainText("blank", { timeout: 60_000 });
  for (const n of [0, 1, 2]) await expect(rows.nth(n)).toContainText("Video OK · 960x540");
  await page.screenshot({ path: "test-results/phase15-screen.png", fullPage: true });
  await page.getByRole("button", { name: "Next" }).click();
  const names = page.locator("main").getByRole("textbox");
  await expect(names).toHaveCount(3);
  for (const [i, n] of ["Blue", "Green", "Red"].entries()) await names.nth(i).fill(n);
  await page.locator("main").getByRole("checkbox").nth(1).uncheck(); // leave Green out
  await page.getByRole("button", { name: "Add cameras" }).click();
  await expect(page.getByText("Cameras added")).toBeVisible({ timeout: 30_000 });

  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const listed = async () => {
    const j = await (await page.request.get("/api/cameras", { headers })).json();
    return Array.isArray(j) ? j : j.cameras || j.items || [];
  };
  await expect.poll(async () => (await listed()).filter((c) => c.status === "online").map((c) => c.name).sort().join(), { timeout: 90_000, intervals: [2000] })
    .toBe("Blue,Red");
  // Live: each camera shows its own part of the screen
  for (const cam of await listed()) {
    const post = await page.request.post(`/api/cameras/${cam.id}/live/start`, { headers });
    expect(post.ok()).toBe(true);
    let jpeg;
    await expect.poll(async () => {
      const r = await page.request.get(`/api/cameras/${cam.id}/live/frame?wait=2`, { headers });
      if (r.status() === 200) jpeg = await r.body();
      return r.status();
    }, { timeout: 40_000 }).toBe(200);
    const [r, , b] = await page.evaluate(async (data) => {
      const img = new Image();
      img.src = `data:image/jpeg;base64,${data}`;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width; c.height = img.height;
      const g = c.getContext("2d");
      g.drawImage(img, 0, 0);
      return [...g.getImageData(6, 6, 1, 1).data];
    }, jpeg.toString("base64"));
    expect(cam.name).toBe(b > r ? "Blue" : "Red");
  }
});
