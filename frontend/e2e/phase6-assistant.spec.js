// Phase 6 in a real browser: the assistant panel on every page.
//  1. It answers from the shop's own data, the number matches the report API, and the source link opens that report.
//  2. "Explain this alert" in an alert's details opens the assistant on that alert.
//  3. Tamil: a Tamil question gets a Tamil answer with the same number.
//  4. A rule request comes back as an unsaved draft (Phase 7) and nothing changes; it refuses questions CamTrack
//     has no data for.
//  5. Keyboard and screen readers: focus moves into the panel, Tab stays inside, Escape closes and returns focus;
//     axe-core finds no serious or critical violations with the panel open, at phone and desktop size.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const OUT = process.env.CAMTRACK_SCREENSHOT_DIR || path.join(process.cwd(), "..", "local", "phase6");

async function seedShop(request) {
  const stamp = Date.now() + Math.floor(Math.random() * 1000);
  const reg = await (await request.post(`${API}/api/auth/register`, {
    data: { organization_name: `Ask Shop ${stamp}`, name: "Ask Owner", email: `ask${stamp}@example.com`, password: "Sup3r-secret-pass!" },
  })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Main Road" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Ask PC" } })).json();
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

async function signIn(page, token, lang = "en") {
  await page.goto("/login");
  await page.evaluate(([t, l]) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", l); }, [token, lang]);
}

async function openAssistant(page) {
  await page.getByTestId("assistant-open").click();
  const panel = page.getByTestId("assistant-panel");
  await expect(panel).toBeVisible();
  return panel;
}

test("answers today's count from the shop's data, matching the report, and links to that report", async ({ page, request }) => {
  const shop = await seedShop(request);
  const { report } = await (await request.get(`${API}/api/reports/period?period=day`, { headers: shop.auth })).json();
  await signIn(page, shop.token);
  await page.goto("/");
  const panel = await openAssistant(page);
  await expect(page.locator("#assistant-input")).toBeFocused();
  await panel.getByRole("button", { name: "How many events today?" }).click();
  const answer = panel.getByTestId("assistant-answer").last();
  await expect(answer).toContainText(`Today: ${report.total_events} events`);
  expect(report.total_events).toBe(4);
  await expect(panel.getByText("Built-in assistant · works offline")).toBeVisible();
  await answer.getByRole("link", { name: /^Report:/ }).click();
  await expect(page).toHaveURL(/\/reports\?period=day&date=\d{4}-\d{2}-\d{2}/);
  await expect(page.getByTestId("assistant-panel")).toHaveCount(0);
  await expect(page.getByTestId("period-total")).toContainText(String(report.total_events));
});

test("Explain this alert opens the assistant on that alert", async ({ page, request }) => {
  const shop = await seedShop(request);
  await signIn(page, shop.token);
  await page.goto("/events");
  await page.getByRole("button", { name: "Details" }).first().click();
  await page.getByTestId("explain-alert").click();
  const panel = page.getByTestId("assistant-panel");
  await expect(panel.getByTestId("assistant-answer").last()).toContainText(/(Front door|Billing counter) at \d{2}:\d{2}/);
  await expect(panel.getByTestId("assistant-answer").last()).toContainText("What it means:");
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(page.getByTestId("explain-alert")).toBeFocused();
});

test("a Tamil question gets a Tamil answer with the same number", async ({ page, request }) => {
  const shop = await seedShop(request);
  await signIn(page, shop.token, "ta");
  await page.goto("/");
  const panel = await openAssistant(page);
  await panel.getByRole("button", { name: "இன்று எத்தனை நிகழ்வுகள்?" }).click();
  await expect(panel.getByTestId("assistant-answer").last()).toContainText("இன்று: 4 நிகழ்வுகள்");
});

test("drafts rules without saving them and refuses what CamTrack has no data for", async ({ page, request }) => {
  const shop = await seedShop(request);
  const rulesBefore = (await (await request.get(`${API}/api/alert-rules`, { headers: shop.auth })).json());
  await signIn(page, shop.token);
  await page.goto("/rules");
  const panel = await openAssistant(page);
  await page.locator("#assistant-input").fill("Create a rule to alert me when someone enters after 10pm");
  await page.keyboard.press("Enter");
  await expect(panel.getByTestId("rule-draft").last()).toBeVisible(); // a draft card; saving needs the owner's Save
  await page.locator("#assistant-input").fill("What were my sales today?");
  await page.keyboard.press("Enter");
  await expect(panel.getByTestId("assistant-answer").last()).toContainText("CamTrack has no sales or money data");
  const rulesAfter = (await (await request.get(`${API}/api/alert-rules`, { headers: shop.auth })).json());
  expect(JSON.stringify(rulesAfter)).toBe(JSON.stringify(rulesBefore));
});

test("panel is keyboard-safe and has no serious accessibility violations at phone and desktop size", async ({ browser, request }) => {
  const shop = await seedShop(request);
  const runs = [];
  for (const vp of [{ width: 390, height: 844 }, { width: 1366, height: 900 }]) {
    const ctx = await browser.newContext({ viewport: vp });
    const page = await ctx.newPage();
    await signIn(page, shop.token);
    await page.goto("/");
    await page.getByTestId("assistant-open").focus();
    await page.keyboard.press("Enter");
    const panel = page.getByTestId("assistant-panel");
    await expect(panel).toBeVisible();
    await panel.getByRole("button", { name: "Are my cameras working?" }).click();
    await expect(panel.getByTestId("assistant-answer").last()).toContainText(/cameras/);
    for (let i = 0; i < 15; i += 1) {
      await page.keyboard.press("Tab");
      expect(await page.evaluate(() => !!document.activeElement?.closest("[data-testid=assistant-panel]"))).toBe(true);
    }
    await page.waitForTimeout(400);
    await settle(page);
    const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const bad = res.violations.filter((v) => ["serious", "critical"].includes(v.impact));
    runs.push({ viewport: `${vp.width}x${vp.height}`, violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })) });
    fs.mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: path.join(OUT, `assistant-${vp.width}.png`) });
    expect(bad, JSON.stringify(bad.map((v) => [v.id, v.nodes.map((n) => n.target)]))).toEqual([]);
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await expect(page.getByTestId("assistant-open")).toBeFocused();
    await ctx.close();
  }
  fs.writeFileSync(path.join(OUT, "axe-assistant.json"), JSON.stringify(runs, null, 1));
});
