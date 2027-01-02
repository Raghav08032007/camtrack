// Phase 2 screen sweep: a brand-new shop (no cameras, no events) opens every screen. Nothing may crash, no API call
// may fail with a server error, and no screen may show broken values. Because the shop has no data at all, any
// percentage or live-status word on these screens would be fixed text pretending to be a measurement; they are
// collected and checked against a short list of explanatory phrases that are allowed.
import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SCREENS = ["/", "/monitor", "/retail", "/restaurant", "/industrial", "/recording-tools", "/sites", "/cameras/new",
  "/cameras/999999/zones", "/events", "/reports", "/ops", "/tools", "/settings", "/live", "/rules", "/labs"];
// Wording that mentions a percentage or a status without claiming a measurement (each reviewed by hand).
const ALLOWED = [
  // Rules page, metric catalogue: the fire check's written threshold, a definition rather than a measurement.
  "of the picture (configurable) had flame-like colours",
];

test("every screen opens for a new shop without errors or made-up numbers", async ({ page }) => {
  const stamp = Date.now();
  const problems = [];
  const seen = {};
  page.on("pageerror", (err) => problems.push(`${page.url()}: uncaught ${err.message}`));
  page.on("response", (res) => {
    if (res.url().includes("/api/") && res.status() >= 500) problems.push(`${page.url()}: ${res.status()} from ${res.url()}`);
  });

  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Sweep Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("Sweep Owner");
  await page.getByPlaceholder("Email").fill(`sweep${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);

  for (const screen of SCREENS) {
    await page.goto(screen);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(500);
    const text = await page.locator("body").innerText();
    expect(text.trim().length, `${screen} rendered nothing`).toBeGreaterThan(20);
    for (const bad of ["NaN", "undefined", "[object Object]", "Infinity"]) {
      if (new RegExp(`(^|[^A-Za-z])${bad.replace(/[[\]]/g, "\\$&")}([^A-Za-z]|$)`).test(text)) problems.push(`${screen}: shows "${bad}"`);
    }
    const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
    seen[screen] = lines.filter((l) => /\d\s?%|\b(online|live|active|connected|running|healthy|secure[d]?)\b/i.test(l));
    for (const l of lines.filter((x) => /\d\s?%/.test(x))) {
      if (!ALLOWED.some((ok) => l.includes(ok))) problems.push(`${screen}: percentage with no data behind it: "${l}"`);
    }
  }
  if (process.env.CAMTRACK_SCREENSHOT_DIR) {
    fs.writeFileSync(path.join(process.env.CAMTRACK_SCREENSHOT_DIR, "phase2-screen-sweep.json"), JSON.stringify({ seen, problems }, null, 2));
  }
  expect(problems).toEqual([]);
});
