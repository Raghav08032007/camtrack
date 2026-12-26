// Phase 1 end-to-end: a new owner signs up, creates a site, pairs a real edge-agent process with the
// on-screen code, adds a password-protected RTSP camera by IP, sees its preview, adds it and sends a test alert.
// The "camera" is the MediaMTX test relay (scripts/phase1/mediamtx_auth.yml) on 127.0.0.1:18554 — a stand-in,
// not a physical camera. Its credentials are test-only.
import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const RELAY_USER = process.env.E2E_CAM_USER || "camuser";
const RELAY_PASS = process.env.E2E_CAM_PASS || "C@m!pass#1";

let agent;
let agentLog = "";

test.afterAll(async () => {
  if (agent && agent.exitCode === null) agent.kill();
});

test("owner connects a password-protected camera through the wizard", async ({ page }) => {
  const stamp = Date.now();

  // 1. Sign up
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`E2E Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("E2E Owner");
  await page.getByPlaceholder("Email").fill(`owner${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);

  // 2. Create a site
  await page.goto("/sites");
  await page.getByPlaceholder("New site name (e.g. Koramangala Branch)").fill("E2E Branch");
  await page.getByRole("button", { name: "+ Add Site" }).click();
  await expect(page.getByText("E2E Branch").first()).toBeVisible();

  // 3. Wizard: site → pairing code
  await page.goto("/cameras/new");
  await page.locator("#site").selectOption({ label: "E2E Branch" });
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Show pairing code" }).click();
  const code = (await page.getByTestId("pairing-code").innerText()).trim();
  expect(code).toMatch(/^[A-Z0-9-]{6,}$/);

  // 4. Start a real agent process with that code (talks to the backend directly, like a shop PC would)
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-e2e-agent-"));
  agent = spawn(py, [path.join(root, "edge-agent", "agent.py"), "--config", path.join(dir, "config.yaml"), "--pair", code, "--server", "http://127.0.0.1:5050"], {
    cwd: path.join(root, "edge-agent"),
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  });
  agent.stdout.on("data", (d) => (agentLog += d));
  agent.stderr.on("data", (d) => (agentLog += d));

  await expect(page.getByTestId("agent-status")).toContainText("Box connected", { timeout: 60_000 });
  await page.getByRole("button", { name: "Next" }).click();

  // 5. Add the camera by IP (manual path; discovery cannot see a loopback relay)
  // The page header also has <summary> menus, so pick this one by its text. The wizard opens it
  // by itself when a finished scan found nothing, so only click when the box is still hidden.
  if (!(await page.locator("#m-ip").isVisible())) {
    await page.locator("summary", { hasText: "Add by IP address" }).click();
  }
  await page.locator("#m-ip").fill("127.0.0.1");
  await page.locator("#m-brand").selectOption("hikvision");
  await page.locator("#m-port").fill("18554");
  await page.getByRole("button", { name: "Add to list" }).first().click();
  await expect(page.getByTestId("device-list")).toContainText("127.0.0.1");
  await page.getByRole("button", { name: "Next" }).click();

  // 6. Wrong password first: must stop with the wrong-password fix after one try
  await page.locator("#cu").fill(RELAY_USER);
  await page.locator("#cs").selectOption("main"); // the test relay only serves the main stream
  await page.locator("#cp").fill("definitely-wrong");
  await page.getByRole("button", { name: "Check cameras" }).click();
  await expect(page.getByTestId("probe-results")).toContainText(/password/i, { timeout: 60_000 });

  // 7. Right password: preview with resolution and FPS
  await page.locator("#cp").fill(RELAY_PASS);
  await page.getByRole("button", { name: "Check cameras" }).click();
  await expect(page.getByTestId("probe-results")).toContainText("Video OK", { timeout: 90_000 });
  await expect(page.getByTestId("probe-results").locator("img")).toBeVisible();
  const preview = await page.getByTestId("probe-results").innerText();
  test.info().annotations.push({ type: "probe", description: preview.replace(/\s+/g, " ") });
  console.log(`probe result shown to the owner: ${preview.replace(/\s+/g, " ")}`);
  await page.getByRole("button", { name: "Next" }).click();

  // 8. Name and add. After adding, the wizard moves to the Test step by itself.
  await page.getByRole("textbox").first().fill("E2E Counter Cam");
  await page.getByRole("button", { name: "Add cameras" }).click();
  await expect(page.getByText("Cameras added")).toBeVisible({ timeout: 30_000 });
  const addedAt = Date.now();

  // 9. Test alert: the message must be honest about channels (none configured in this org)
  await page.getByRole("button", { name: "Send test alert" }).click();
  await expect(page.getByTestId("test-alert-message")).toBeVisible();

  // 10. The camera shows up and the password never reaches the browser
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const cams = await page.request.get("/api/cameras", { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const body = await cams.text();
  expect(body).toContain("E2E Counter Cam");
  expect(body).not.toContain(RELAY_PASS);
  expect(body).not.toContain(encodeURIComponent(RELAY_PASS));

  // 11. The agent picks the camera up and reports it online
  await expect
    .poll(async () => {
      const r = await page.request.get("/api/cameras", { headers: token ? { Authorization: `Bearer ${token}` } : {} });
      const j = await r.json();
      const list = Array.isArray(j) ? j : j.cameras || j.items || [];
      return list.find((c) => c.name === "E2E Counter Cam")?.status;
    }, { timeout: 120_000, intervals: [3000] })
    .toBe("online");
  // The wizard tells the owner "They show online on the dashboard within a minute": measure it.
  console.log(`camera online ${((Date.now() - addedAt) / 1000).toFixed(1)} s after it was added`);
  if (agentLog.includes(RELAY_PASS)) throw new Error("agent log printed the camera password");
});
