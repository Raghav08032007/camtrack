// Phase 5 in a real browser: the owner-jobs app shell.
//  1. Accessibility: axe-core (WCAG 2.0/2.1 A and AA rules) on every core screen at phone (390x844) and desktop
//     (1366x900) size, signed out and signed in with real seeded data. Gate: 0 serious or critical violations.
//  2. Phone navigation: the bottom bar holds Today/Live/Alerts/Reports/More, "More" opens a sheet with the rest,
//     Escape closes it, and Labs screens carry the "not yet proven" notice.
//  3. Language: switching to Tamil and Hindi changes the navigation and the page language, and survives a reload.
//  4. Today: the "Needs a look" count is the number of unrated high/critical alerts, and rating one lowers it.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle as settleMotion } from "./settle.js";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const OUT = process.env.CAMTRACK_SCREENSHOT_DIR || path.join(process.cwd(), "..", "local", "phase5");
const CORE = ["/", "/live", "/events", "/reports", "/rules", "/sites", "/settings", "/labs", "/cameras/new"];
const PUBLIC = ["/login", "/register"];
const VIEWPORTS = [{ width: 390, height: 844, name: "390x844" }, { width: 1366, height: 900, name: "1366x900" }];

async function seedShop(request) {
  const stamp = Date.now() + Math.floor(Math.random() * 1000);
  const reg = await (await request.post(`${API}/api/auth/register`, {
    data: { organization_name: `Shell Shop ${stamp}`, name: "Shell Owner", email: `shell${stamp}@example.com`, password: "Sup3r-secret-pass!" },
  })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Main Road" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Shell PC" } })).json();
  const cams = [];
  for (const [name, ip] of [["Front door", "192.168.1.64"], ["Billing counter", "192.168.1.65"]]) {
    const res = await request.post(`${API}/api/cameras`, { headers: auth, data: { name, rtsp_url: `rtsp://${ip}:554/x`, site_id: site.id } });
    expect(res.status()).toBe(201);
    cams.push(await res.json());
  }
  for (const cam of cams) {
    for (const [type, severity] of [["intrusion", "high"], ["loitering", "medium"]]) {
      const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: { camera_id: cam.id, type, severity } });
      expect(r.status()).toBeLessThan(300);
    }
  }
  return { token: reg.access_token, auth, cams };
}

async function signIn(page, token) {
  await page.goto("/login");
  await page.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); }, token);
}

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await expect(page.getByRole("status").filter({ hasText: /^Loading/ })).toHaveCount(0);
  await page.waitForTimeout(300);
}

test("core screens have no serious or critical accessibility violations at phone and desktop size", async ({ browser, request }) => {
  const shop = await seedShop(request);
  const report = { tags: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"], runs: [] };
  const serious = [];
  for (const vp of VIEWPORTS) {
    for (const signedIn of [false, true]) {
      const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await ctx.newPage();
      if (signedIn) await signIn(page, shop.token);
      for (const route of signedIn ? CORE : PUBLIC) {
        await page.goto(route);
        await settle(page);
        await settleMotion(page);
        const res = await new AxeBuilder({ page }).withTags(report.tags).analyze();
        const run = { viewport: vp.name, route, passes: res.passes.length,
          violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help,
            targets: v.nodes.slice(0, 5).map((n) => n.target.join(" ")) })) };
        report.runs.push(run);
        for (const v of run.violations) if (["serious", "critical"].includes(v.impact)) serious.push(`${vp.name} ${route}: ${v.id} (${v.impact}) x${v.nodes} ${v.targets.join(", ")}`);
      }
      if (signedIn) {
        // Open states: the phone "More" sheet and the rule editor dialog.
        const opened = [];
        if (vp.width < 1024) {
          await page.goto("/");
          await settle(page);
          await page.getByRole("button", { name: "More" }).click();
          opened.push(["more-sheet", page.getByRole("dialog", { name: "More" })]);
        } else {
          await page.goto("/rules");
          await settle(page);
          await page.getByRole("button", { name: "New rule" }).click();
          opened.push(["rule-editor", page.getByRole("dialog", { name: "Edit alert rule" })]);
        }
        for (const [label, dlg] of opened) {
          await expect(dlg).toBeVisible();
          await settleMotion(page);
          const res = await new AxeBuilder({ page }).withTags(report.tags).analyze();
          const run = { viewport: vp.name, route: label, passes: res.passes.length,
            violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help,
              targets: v.nodes.slice(0, 5).map((n) => n.target.join(" ")) })) };
          report.runs.push(run);
          for (const v of run.violations) if (["serious", "critical"].includes(v.impact)) serious.push(`${vp.name} ${label}: ${v.id} (${v.impact}) x${v.nodes} ${v.targets.join(", ")}`);
        }
      }
      await ctx.close();
    }
  }
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, "axe-report.json"), JSON.stringify(report, null, 2));
  const total = report.runs.reduce((n, r) => n + r.violations.length, 0);
  console.log(`MEASURED axe: ${report.runs.length} screen runs, ${total} violation types in all, ${serious.length} serious/critical`);
  expect(serious).toEqual([]);
});

test("phone navigation: bottom bar, More sheet, Labs notice", async ({ page, request }) => {
  const shop = await seedShop(request);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, shop.token);
  await page.goto("/");
  const bar = page.getByRole("navigation", { name: "Main" }).last();
  await expect(bar).toBeVisible();
  for (const name of ["Today", "Live", "Alerts", "Reports", "More"]) await expect(bar.getByRole(name === "More" ? "button" : "link", { name })).toBeVisible();
  // The sidebar is hidden on phones, so its links must not be reachable either.
  await expect(page.getByRole("link", { name: "Cameras & Sites" })).toHaveCount(0);

  await bar.getByRole("link", { name: "Live" }).click();
  await expect(page).toHaveURL(/\/live$/);
  await expect(page.getByRole("heading", { level: 1, name: "Live" })).toBeVisible();
  await expect(page.locator("#main")).toBeFocused();
  await expect(page).toHaveTitle("Live · CamTrack");

  await bar.getByRole("button", { name: "More" }).click();
  const sheet = page.getByRole("dialog", { name: "More" });
  await expect(sheet).toBeVisible();
  for (const name of ["Rules", "Cameras & Sites", "Settings", "Labs"]) await expect(sheet.getByRole("link", { name })).toBeVisible();
  // Tab stays inside the open sheet.
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => Boolean(document.activeElement?.closest("[role=dialog]")))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(bar.getByRole("button", { name: "More" })).toBeFocused();

  await bar.getByRole("button", { name: "More" }).click();
  await page.getByRole("dialog", { name: "More" }).getByRole("link", { name: "Labs" }).click();
  await expect(page).toHaveURL(/\/labs$/);
  await expect(page.getByTestId("labs-tools").getByRole("link")).not.toHaveCount(0);
  await page.getByTestId("labs-tools").getByRole("link").first().click();
  await expect(page.locator("main").getByText("Not yet proven on real cameras.", { exact: true })).toBeVisible();

  // Old addresses still work.
  await page.goto("/alerts");
  await expect(page).toHaveURL(/\/rules$/);
});

test("language switch changes navigation and page language, and survives a reload", async ({ page, request }) => {
  const shop = await seedShop(request);
  await page.setViewportSize({ width: 1366, height: 900 });
  await signIn(page, shop.token);
  await page.goto("/");
  const side = page.getByRole("navigation", { name: "Main" }).first();
  await expect(side.getByRole("link", { name: "Today" })).toBeVisible();

  await page.locator("#lang-side").selectOption("ta");
  await expect(page.locator("html")).toHaveAttribute("lang", "ta");
  await expect(page.getByRole("link", { name: "இன்று" })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "ta");
  await expect(page.getByRole("link", { name: "இன்று" })).toBeVisible();

  await page.locator("#lang-side").selectOption("hi");
  await expect(page.locator("html")).toHaveAttribute("lang", "hi");
  await expect(page.getByRole("link", { name: "आज" })).toBeVisible();
  // The camera wizard follows the same choice.
  await page.goto("/cameras/new");
  expect(await page.evaluate(() => localStorage.getItem("ct_lang"))).toBe("hi");
  await page.locator("#lang-side").selectOption("en");
  await expect(page.getByRole("link", { name: "Today" })).toBeVisible();
});

test("Today counts unrated serious alerts from the event log, and rating one lowers the count", async ({ page, request }) => {
  const shop = await seedShop(request);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, shop.token);
  await page.goto("/");
  await expect(page.getByTestId("status-line")).toContainText("2 alerts need a look");
  await expect(page.getByTestId("needs-look-item")).toHaveCount(2);
  await expect(page.getByTestId("count-events")).toContainText("4");
  const rated = page.waitForResponse((r) => r.url().includes("/feedback") && r.request().method() === "PATCH");
  await page.getByTestId("needs-look-item").first().getByRole("button", { name: "Correct" }).click();
  expect((await rated).status()).toBe(200);
  await expect(page.getByTestId("status-line")).toContainText("1 alert needs a look");
  await expect(page.getByTestId("needs-look-item")).toHaveCount(1);
});

test("Today never says 'no cameras' when the camera list could not be loaded", async ({ page, request }) => {
  const shop = await seedShop(request);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/cameras", (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"error":"forced"}' }));
  await signIn(page, shop.token);
  await page.goto("/");
  await expect(page.getByTestId("status-line")).toHaveText("Could not check your cameras just now.", { timeout: 30_000 });
  await expect(page.getByText("No cameras yet.")).toHaveCount(0);
  await expect(page.getByRole("alert").getByRole("button", { name: "Try again" })).toBeVisible();
});
