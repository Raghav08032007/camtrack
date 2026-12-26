// Phase 7 in a real browser: rules from plain words.
//  1. The owner types a rule; the assistant shows a draft card; nothing is saved until Save; Save creates the rule
//     (it shows on the Rules page with its change in "Recent changes"); Undo on the card removes it again.
//  2. A place with no zone: the assistant asks which camera, the owner picks one, draws the zone on the card
//     (keyboard: "Use the whole picture") and saves; the zone and the rule exist.
//  3. Opening hours saved in Settings are used by an "opening hours" rule.
//  4. axe-core finds no serious or critical violations with a draft card open, at phone and desktop size.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const OUT = process.env.CAMTRACK_SCREENSHOT_DIR || path.join(process.cwd(), "..", "local", "phase7");
const SQUARE = [{ x: 0.1, y: 0.1 }, { x: 0.9, y: 0.1 }, { x: 0.9, y: 0.9 }, { x: 0.1, y: 0.9 }];

async function seedShop(request, { storeRoom = true } = {}) {
  const stamp = Date.now() + Math.floor(Math.random() * 1000);
  const reg = await (await request.post(`${API}/api/auth/register`, {
    data: { organization_name: `Rule Shop ${stamp}`, name: "Rule Owner", email: `rule${stamp}@example.com`, password: "Sup3r-secret-pass!" },
  })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const cams = [];
  for (const [name, ip] of [["Front door", "192.0.2.10"], ["Back store", "192.0.2.11"]]) {
    const res = await request.post(`${API}/api/cameras`, {
      headers: auth, data: { name, rtsp_url: `rtsp://${ip}:554/x`, seed_retail_zones: false },
    });
    expect(res.status()).toBe(201);
    cams.push(await res.json());
  }
  if (storeRoom) {
    const z = await request.post(`${API}/api/cameras/${cams[1].id}/zones`, {
      headers: auth, data: { name: "Store room", type: "intrusion", polygon_json: SQUARE },
    });
    expect(z.status()).toBe(201);
  }
  return { token: reg.access_token, auth, cams };
}

async function signIn(page, token) {
  await page.goto("/login");
  await page.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); }, token);
}

async function ask(page, text) {
  if (!(await page.getByTestId("assistant-panel").count())) await page.getByTestId("assistant-open").click();
  const panel = page.getByTestId("assistant-panel");
  await page.locator("#assistant-input").fill(text);
  await page.keyboard.press("Enter");
  return panel;
}

const rules = async (request, auth) => (await (await request.get(`${API}/api/alert-rules`, { headers: auth })).json()).rules;

test("drafts a rule from plain words, saves only on Save, shows it on Rules, and Undo removes it", async ({ page, request }) => {
  const shop = await seedShop(request);
  const before = await rules(request, shop.auth);
  await signIn(page, shop.token);
  await page.goto("/");
  const panel = await ask(page, "Tell me if anyone enters the store room at night");
  const card = panel.getByTestId("rule-draft").last();
  await expect(card).toBeVisible();
  await expect(card.getByTestId("rule-draft-summary")).toContainText("Store room");
  await expect(card.getByTestId("rule-draft-summary")).toContainText("22:00");
  expect(await rules(request, shop.auth)).toEqual(before); // a draft changes nothing

  await card.getByTestId("rule-draft-save").click();
  await expect(card.getByText("Saved")).toBeVisible();
  const after = await rules(request, shop.auth);
  expect(after.length).toBe(before.length + 1);
  const created = after.find((r) => !before.some((b) => b.id === r.id));
  expect(created.event_types).toEqual(["intrusion"]);
  expect(created.schedule).toMatchObject({ start: "22:00", end: "06:00" });
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, "e2e-draft-saved.png") });

  await card.getByRole("link", { name: "Open Rules" }).click();
  await expect(page).toHaveURL(/\/rules$/);
  await expect(page.getByTestId("rule-list")).toContainText(created.name);
  await expect(page.getByTestId("rule-changes")).toContainText(created.name);
  await expect(page.getByTestId("rule-changes")).toContainText("(assistant)");

  // Undo from the Rules page's Recent changes.
  await page.getByTestId("rule-changes").locator("li").first().getByRole("button", { name: "Undo" }).click();
  await expect(page.getByTestId("rule-changes")).toContainText("Undone");
  expect((await rules(request, shop.auth)).some((r) => r.id === created.id)).toBe(false);
});

test("Undo on the draft card removes the saved rule", async ({ page, request }) => {
  const shop = await seedShop(request);
  const before = await rules(request, shop.auth);
  await signIn(page, shop.token);
  await page.goto("/");
  const panel = await ask(page, "Tell me if anyone enters the store room at night");
  const card = panel.getByTestId("rule-draft").last();
  await card.getByTestId("rule-draft-save").click();
  await card.getByTestId("rule-draft-undo").click();
  await expect(card.getByText("Undone.")).toBeVisible();
  expect((await rules(request, shop.auth)).map((r) => r.id)).toEqual(before.map((r) => r.id));
});

test("asks which camera for a new place, then the owner draws the zone on the card and saves", async ({ page, request }) => {
  const shop = await seedShop(request);
  await signIn(page, shop.token);
  await page.goto("/");
  const panel = await ask(page, "Tell me if anyone goes into the godown");
  const question = panel.getByTestId("rule-draft").last();
  await expect(question).toContainText("Which camera shows it?");
  await question.getByRole("button", { name: "Back store" }).click();

  const card = panel.getByTestId("rule-draft").last();
  await expect(card.getByTestId("zone-sketch")).toBeVisible();
  await card.getByTestId("rule-draft-save").click(); // no zone yet: it says what to do
  await expect(card.getByRole("alert")).toContainText("Draw the zone first");
  const area = card.getByTestId("zone-sketch-area");
  const box = await area.boundingBox();
  for (const [fx, fy] of [[0.2, 0.2], [0.8, 0.25], [0.5, 0.8]]) await page.mouse.click(box.x + box.width * fx, box.y + box.height * fy);
  await expect(card.getByText("3 corner(s) placed")).toBeVisible();
  await card.getByRole("button", { name: "Remove last corner" }).click();
  await expect(card.getByText("2 corner(s) placed")).toBeVisible();
  await card.getByRole("button", { name: "Use the whole picture" }).press("Enter"); // the keyboard path
  await expect(card.getByText("4 corner(s) placed")).toBeVisible();
  await card.getByTestId("rule-draft-save").click();
  await expect(card.getByText("Saved")).toBeVisible();

  const zones = await (await request.get(`${API}/api/cameras/${shop.cams[1].id}/zones`, { headers: shop.auth })).json();
  const godown = (zones.zones || zones).find((z) => z.name === "Godown");
  expect(godown).toBeTruthy();
  const rule = (await rules(request, shop.auth)).find((r) => (r.zone_ids || []).includes(godown.id));
  expect(rule.event_types).toEqual(["intrusion"]);
});

test("opening hours set in Settings are used by an opening-hours rule", async ({ page, request }) => {
  const shop = await seedShop(request);
  await signIn(page, shop.token);
  await page.goto("/");
  let panel = await ask(page, "Tell me if anyone enters the store room when the shop is closed");
  await expect(panel.getByTestId("rule-draft").last()).toContainText("Set your opening hours in Settings");
  await panel.getByTestId("rule-draft").last().getByRole("link", { name: "Set your opening hours in Settings" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  const hours = page.getByTestId("opening-hours");
  for (const d of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]) await hours.getByLabel(d).check();
  await hours.getByLabel("Opens at").fill("09:30");
  await hours.getByLabel("Closes at").fill("20:00");
  await page.getByRole("button", { name: "Save Alert Settings" }).click();
  await expect.poll(async () => (await (await request.get(`${API}/api/settings/alerts`, { headers: shop.auth })).json())
    .organization.opening_hours).toEqual({ days: [0, 1, 2, 3, 4, 5], start: "09:30", end: "20:00" });

  panel = await ask(page, "Tell me if anyone enters the store room when the shop is closed");
  const card = panel.getByTestId("rule-draft").last();
  await expect(card.getByTestId("rule-draft-summary")).toContainText("20:00");
  await expect(card.getByTestId("rule-draft-summary")).toContainText("09:30");
});

test("draft card has no serious accessibility violations at phone and desktop size", async ({ browser, request }) => {
  const shop = await seedShop(request);
  const runs = [];
  for (const vp of [{ width: 390, height: 844 }, { width: 1366, height: 900 }]) {
    const ctx = await browser.newContext({ viewport: vp });
    const page = await ctx.newPage();
    await signIn(page, shop.token);
    await page.goto("/");
    const panel = await ask(page, "Tell me if anyone goes into the godown (camera: Back store)");
    await expect(panel.getByTestId("zone-sketch")).toBeVisible();
    await settle(page);
    const res = await new AxeBuilder({ page }).include("[data-testid=assistant-panel]").analyze();
    const bad = res.violations.filter((v) => ["serious", "critical"].includes(v.impact));
    runs.push({ viewport: vp, violations: bad.map((v) => v.id) });
    expect(bad, JSON.stringify(bad.map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) })))).toEqual([]);
    fs.mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: path.join(OUT, `e2e-draft-card-${vp.width}.png`) });
    await ctx.close();
  }
  fs.writeFileSync(path.join(OUT, "axe_runs.json"), JSON.stringify(runs, null, 1));
});
