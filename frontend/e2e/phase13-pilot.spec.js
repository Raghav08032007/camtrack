import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// Phase 13, through the owner's screens: start a pilot (consent first), alerts arrive from the shop PC and the owner
// rates them on Alerts & Clips, the pilot scorecard counts exactly those ratings, the weekly questions are answered,
// the anonymised pilot report is downloaded and accepted by scripts/pilot_promotion.py, and the pilot is ended.
const API = "http://127.0.0.1:5050";
const PASSWORD = "Sup3r-secret-pass!";
const REPO = path.resolve(process.cwd(), "..");

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
  }
}

test("owner runs a pilot: consent, rated alerts on the scorecard, weekly answers, report, end", async ({ page, request }) => {
  test.setTimeout(240_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const email = `pilot-${id}@example.com`;
  const shop = `Pilot Shop ${id}`;
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: shop, name: "Owner",
    email, password: PASSWORD } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Main" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Shop PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Door", site_id: site.id,
    rtsp_url: "rtsp://192.0.2.61:554/cam", seed_retail_zones: false } })).json();

  await page.goto("/login");
  await page.evaluate(() => { localStorage.clear(); localStorage.setItem("ct_lang", "en"); });
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);

  // 1. Start the pilot: the consent text is shown and the button waits for the tick.
  await page.goto("/settings");
  const section = page.getByTestId("pilot-settings");
  await expect(section.getByTestId("pilot-consent-text")).toContainText("no footage");
  const start = section.getByRole("button", { name: "Start the pilot" });
  await expect(start).toBeDisabled();
  await section.getByLabel(/How many days/).fill("14");
  await section.getByLabel("I agree to what the pilot records, as described above.").check();
  await start.click();
  await expect(section.getByTestId("pilot-progress")).toContainText(/Pilot P-[0-9A-F]{6} · day 1 of 14/);
  await expect(section.getByTestId("pilot-scorecard")).toContainText("No alerts yet during this pilot.");
  const shopCode = (await section.getByTestId("pilot-progress").textContent()).match(/P-[0-9A-F]{6}/)[0];

  // 2. Three alerts arrive after the pilot started; the owner rates two of them.
  await page.waitForTimeout(1100);
  for (const [type, severity] of [["intrusion", "high"], ["intrusion", "high"], ["loitering", "medium"]]) {
    const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: {
      camera_id: cam.id, type, severity, occurred_at: new Date().toISOString() } });
    expect(r.status(), await r.text()).toBe(201);
  }
  await page.goto("/events");
  await expect(page.getByRole("button", { name: "Correct alert" })).toHaveCount(3);
  const rated = (want) => page.waitForResponse((r) => r.url().includes("/feedback") && r.request().method() === "PATCH" && r.ok()
    && r.request().postDataJSON().feedback === want);
  await Promise.all([rated("up"), page.getByRole("button", { name: "Correct alert" }).nth(0).click()]);
  await Promise.all([rated("down"), page.getByRole("button", { name: "False alarm" }).nth(1).click()]);

  // 3. The scorecard counts exactly those ratings.
  await page.goto("/settings");
  const row = section.getByTestId("pilot-feature-zones_and_line_cross");
  await expect(row.getByRole("cell")).toHaveText(["3", "2", "50.0%", "–"]);  // camera online < 24 h: no per-day figure yet
  await expect(section.getByTestId("pilot-scorecard")).toContainText("1 alert(s) not rated yet.");

  // 4. This week's questions.
  const checkin = section.getByTestId("pilot-checkin");
  await checkin.getByRole("radio", { name: "4" }).check();
  await checkin.getByRole("radio", { name: "Maybe" }).check();
  await checkin.getByLabel(/per month, in ₹/).fill("499");
  await checkin.getByLabel(/Anything else/).fill("The night alerts helped");
  await checkin.getByRole("button", { name: "Save this week's answers" }).click();
  await expect(checkin.getByRole("status")).toHaveText("Thank you. This week's answers are saved.");

  await a11y(page);

  // 5. Download the report: anonymised, comments left out, and the promotion script accepts it.
  await page.setViewportSize({ width: 1440, height: 900 });
  const download = page.waitForEvent("download");
  await section.getByRole("button", { name: "Download pilot report" }).click();
  const file = path.join(os.tmpdir(), `camtrack-pilot-${id}.json`);
  await (await download).saveAs(file);
  const text = fs.readFileSync(file, "utf-8");
  const rep = JSON.parse(text);
  expect(rep.schema).toBe("camtrack-pilot-report/1");
  expect(rep.shop_code).toBe(shopCode);
  for (const secret of [shop, email, "Door", "192.0.2.61", "rtsp", "night alerts"]) expect(text).not.toContain(secret);
  expect(rep.features.zones_and_line_cross).toMatchObject({ alerts: 3, rated_correct: 1, rated_wrong: 1, unrated: 1 });
  expect(rep.checkins).toEqual([{ usefulness: 4, would_pay: "maybe", monthly_price_inr: 499, created_at: expect.any(String) }]);
  const out = execFileSync(path.join(REPO, ".venv", ...(process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"])), [path.join(REPO, "scripts", "pilot_promotion.py"), file,
    "--out-md", path.join(os.tmpdir(), `camtrack-pilot-${id}.md`)], { cwd: REPO, encoding: "utf-8" });
  expect(out).toContain("1 report(s) used, 0 refused");
  const md = fs.readFileSync(path.join(os.tmpdir(), `camtrack-pilot-${id}.md`), "utf-8");
  expect(md).toContain(`| ${shopCode} |`);
  expect(md).toMatch(/\| zones_and_line_cross \| EXPERIMENTAL \| EXPERIMENTAL \| \*\*NOT_ENOUGH_DATA\*\* \| 0 of 1 \|/);

  // 6. End the pilot; the audit log shows start, download and end.
  page.once("dialog", (d) => d.accept());
  await section.getByRole("button", { name: "End the pilot" }).click();
  await expect(section.getByTestId("pilot-progress")).toContainText("ended");
  await expect(section.getByTestId("pilot-checkin")).toHaveCount(0);
  await expect(section.getByTestId("pilot-start")).toBeVisible();
  const log = page.getByTestId("audit-log");
  await page.reload();
  for (const action of ["PILOT_STARTED", "PILOT_REPORT_DOWNLOADED", "PILOT_ENDED"]) {
    await expect(log).toContainText(action);
  }
});
