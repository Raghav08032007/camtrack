// Phase 2 labelling screen, driven in a real browser: a person removes a wrong box, draws a missed one,
// confirms the frame, corrects the count, rates the event, and the confirmed labels land on disk.
// Uses a synthetic test clip (tests/fixtures/phase2_label_store.py), never customer footage.
import { test, expect } from "@playwright/test";
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const PORT = 8799;
const BASE = `http://127.0.0.1:${PORT}`;
let server;
let dir;
let clipId;

test.beforeAll(async () => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "camtrack-label-e2e-"));
  clipId = execFileSync(py, [path.join(root, "tests", "fixtures", "phase2_label_store.py"), dir], { cwd: root }).toString().trim();
  server = spawn(py, [path.join(root, "scripts", "phase2", "label_server.py"), "--eval-dir", dir, "--port", String(PORT)],
    { cwd: root, stdio: "ignore" });
  for (let i = 0; i < 60; i++) {
    try { if ((await fetch(`${BASE}/api/clips`)).ok) return; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("labelling server did not start");
});

test.afterAll(() => {
  if (server) server.kill();
  if (dir) fs.rmSync(dir, { recursive: true, force: true });
});

test("a person corrects and confirms the model's labels, and only that is saved", async ({ page }) => {
  await page.goto(`${BASE}/`);
  await page.getByLabel("Your name").fill("E2E labeller");
  await page.getByRole("button", { name: /Door/ }).click();
  await expect(page.locator("#fpos")).toContainText("Frame 1 of");

  const labelsFile = path.join(dir, "labels", `${clipId}.json`);
  const clip = await (await fetch(`${BASE}/api/clips/${clipId}`)).json();
  const first = String(clip.label_frames[0]);
  const modelBox = clip.labels.frames[first].boxes[0].box;   // the stand-in "detector" found the rectangle

  const canvas = page.locator("#boxes");
  await expect.poll(async () => (await canvas.boundingBox()).width).toBeGreaterThan(100);
  const bb = await canvas.boundingBox();
  const at = (x, y) => [bb.x + x * bb.width, bb.y + y * bb.height];

  // remove the model's box (pretend it was wrong), then draw one the model "missed"
  await page.mouse.click(...at((modelBox[0] + modelBox[2]) / 2, (modelBox[1] + modelBox[3]) / 2));
  await page.getByRole("button", { name: "Remove selected box" }).click();
  await page.mouse.move(...at(0.65, 0.2));
  await page.mouse.down();
  await page.mouse.move(...at(0.75, 0.35), { steps: 5 });
  await page.mouse.move(...at(0.85, 0.5), { steps: 5 });
  await page.mouse.up();
  await page.getByRole("button", { name: /Confirm frame/ }).click();
  await expect(page.locator("#status")).toContainText(`Saved. 1/${clip.label_frames.length} frames confirmed`);
  expect(fs.existsSync(labelsFile)).toBe(true);

  // counts: the person counted 2 people coming in; the model said 1
  await page.getByRole("tab", { name: "Counts" }).click();
  await page.getByRole("button", { name: /Play/ }).click();
  await page.waitForTimeout(600);
  await page.getByRole("button", { name: /Pause/ }).click();
  await page.locator('input[data-line="1"][data-dir="in"]').fill("2");
  await page.locator('input[data-line="1"][data-dir="in"]').blur();
  await page.getByRole("button", { name: "Confirm counts" }).click();
  await expect(page.locator("#status")).toContainText("counts confirmed");

  // events: the after-hours event is real; then mark the events reviewed
  await page.getByRole("tab", { name: "Events" }).click();
  await page.getByRole("button", { name: "correct", exact: true }).click();
  await page.getByRole("button", { name: "Events reviewed" }).click();
  await expect(page.locator("#status")).toContainText("events reviewed");

  const saved = JSON.parse(fs.readFileSync(labelsFile, "utf-8"));
  expect(saved.labeller).toBe("E2E labeller");
  const f = saved.frames[first];
  expect(f.confirmed).toBe(true);
  expect(f.boxes.map((b) => b.origin)).toEqual(["person"]);     // model box removed, drawn box kept
  expect(f.boxes[0].box[0]).toBeGreaterThan(0.6);
  expect(Object.values(saved.frames).filter((x) => x.confirmed).length).toBe(1);   // only the confirmed frame
  expect(saved.counts).toMatchObject({ confirmed: true, lines: { 1: { in: 2, out: 0, model_in: 1, model_out: 0 } } });
  expect(saved.events_confirmed).toBe(true);
  expect(saved.events.map((e) => [e.type, e.verdict])).toEqual([["after_hours", "correct"]]);

  if (process.env.CAMTRACK_SCREENSHOT_DIR) {
    await page.screenshot({ path: path.join(process.env.CAMTRACK_SCREENSHOT_DIR, "phase2-labelling-screen.png"), fullPage: true });
  }
});
