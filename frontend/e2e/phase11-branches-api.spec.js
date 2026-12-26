import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { createHmac, randomUUID } from "node:crypto";
import http from "node:http";

// Phase 11: branches, a branch-limited manager, API keys and signed webhooks, driven through the owner's screens.
// Events arrive through the real edge-agent API on two paired agents (one per branch). The webhook receiver is a
// local HTTP server started by this test (the test backend allows private addresses; production does not).
const API = "http://127.0.0.1:5050";

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
  }
}

function receiver() {
  const got = [];
  const srv = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => { got.push({ headers: req.headers, body }); res.writeHead(200); res.end("ok"); });
  });
  return new Promise((resolve) => srv.listen(0, "127.0.0.1", () => resolve({ srv, got, url: `http://127.0.0.1:${srv.address().port}/camtrack` })));
}

test("owner compares branches, limits a manager to one branch, and connects an app by API key and webhook", async ({ page, request, browser }) => {
  test.setTimeout(180_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const ownerEmail = `branches-${id}@example.com`;
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Chain ${id}`, name: "Owner",
    email: ownerEmail, password: "Sup3r-secret-pass!" } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const branches = {};
  for (const [name, events] of [["Anna Nagar", 3], ["T Nagar", 2]]) {
    const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name } })).json();
    const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
    const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: `${name} PC` } })).json();
    const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: `${name} counter`, site_id: site.id,
      rtsp_url: "rtsp://192.0.2.50:554/cam", seed_retail_zones: false } })).json();
    for (let i = 0; i < events; i += 1) {
      const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: {
        camera_id: cam.id, type: "intrusion", severity: "high", source_uid: randomUUID(),
        occurred_at: new Date(Date.now() - (i + 1) * 60_000).toISOString() } });
      expect(r.status(), await r.text()).toBe(201);
    }
    branches[name] = { site, cam, events };
  }

  await page.goto("/login");
  await page.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); }, reg.access_token);
  await page.setViewportSize({ width: 1440, height: 900 });

  // 1. Branches: one row per branch (and the sign-up "Main Site"), a totals row, and a statement that they add up.
  await page.goto("/");
  await page.getByRole("link", { name: "Branches" }).click();
  await expect(page.getByRole("heading", { name: "Branches", level: 1 })).toBeVisible();
  await expect(page.getByTestId("branch-row")).toHaveCount(3);
  const anna = page.getByTestId("branch-row").filter({ hasText: "Anna Nagar" });
  await expect(anna.locator("td").nth(1)).toHaveText("3");
  await expect(page.getByTestId("branch-row").filter({ hasText: "T Nagar" }).locator("td").nth(1)).toHaveText("2");
  await expect(page.getByTestId("branch-total").locator("td").nth(1)).toHaveText("5");
  await expect(page.getByTestId("branch-source")).toContainText("The branches add up to the totals.");
  await a11y(page);
  await page.setViewportSize({ width: 1440, height: 900 });

  // 2. Settings: invite a manager who sees only Anna Nagar.
  await page.goto("/settings");
  const mgrEmail = `mgr-${id}@example.com`;
  await page.locator("#inv-name").fill("Priya");
  await page.locator("#inv-email").fill(mgrEmail);
  await page.locator("#inv-pass").fill("Mgr-pass-123");
  await page.getByLabel("Every branch, including new ones").uncheck();
  await page.getByRole("checkbox", { name: "Anna Nagar", exact: true }).check();
  await page.getByRole("button", { name: "Invite", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Invited." })).toBeVisible();
  await expect(page.getByTestId("team-person").filter({ hasText: "Priya" })).toContainText("sees Anna Nagar");

  // 3. API key: shown once, works on the read-only API, then only its prefix is listed.
  await page.locator("#key-name").fill("Accounts app");
  await page.getByRole("button", { name: "Create key" }).click();
  const shown = page.getByTestId("shown-once");
  await expect(shown).toContainText('API key "Accounts app"');
  const key = (await shown.locator("code").innerText()).trim();
  expect(key).toMatch(/^ctk_[0-9a-f]{8}_/);
  const v1 = await (await request.get(`${API}/api/v1/events?limit=50`, { headers: { Authorization: `Bearer ${key}` } })).json();
  expect(v1.events).toHaveLength(5);
  expect((await request.get(`${API}/api/v1/cameras`, { headers: { Authorization: `Bearer ${key}` } })).status()).toBe(403);
  await shown.getByRole("button", { name: "I have saved it" }).click();
  await expect(page.getByTestId("api-key")).toContainText(key.slice(0, 12));
  expect(await page.content()).not.toContain(key);

  // 4. Webhook: add, copy the signing secret, send a test, and check the signature as a receiver would.
  const rx = await receiver();
  try {
    await page.locator("#hook-url").fill(rx.url);
    await page.locator("#hook-sev").selectOption("high");
    await page.getByRole("button", { name: "Add webhook" }).click();
    const secret = (await page.getByTestId("shown-once").locator("code").innerText()).trim();
    expect(secret).toMatch(/^whsec_/);
    await page.getByTestId("shown-once").getByRole("button", { name: "I have saved it" }).click();
    await page.getByRole("button", { name: "Send a test" }).click();
    await expect(page.getByTestId("webhook-test-result")).toContainText("Test delivered (answer 200).");
    expect(rx.got).toHaveLength(1);
    const { headers, body } = rx.got[0];
    const [, ts, sig] = headers["x-camtrack-signature"].match(/^t=(\d+),v1=([0-9a-f]{64})$/);
    expect(createHmac("sha256", secret).update(`${ts}.${body}`).digest("hex")).toBe(sig);
    expect(JSON.parse(body).type).toBe("test");
    await expect(page.getByTestId("webhook-delivery").first()).toContainText("delivered (200)");
    await a11y(page);
  } finally {
    rx.srv.close();
  }

  // 4b. Revoking asks first: "Cancel" keeps the key working, "OK" stops it at once. Removing the webhook asks too.
  const asked = [];
  let answer = false;
  const onDialog = (d) => { asked.push(d.message()); return answer ? d.accept() : d.dismiss(); };
  page.on("dialog", onDialog);
  await page.getByTestId("api-key").getByRole("button", { name: "Revoke" }).click();
  expect(asked.at(-1)).toBe("Revoke the key \u201cAccounts app\u201d? Apps using it stop working at once.");
  expect((await request.get(`${API}/api/v1/events`, { headers: { Authorization: `Bearer ${key}` } })).status()).toBe(200);
  answer = true;
  await page.getByTestId("api-key").getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByTestId("api-key")).toContainText("revoked");
  expect((await request.get(`${API}/api/v1/events`, { headers: { Authorization: `Bearer ${key}` } })).status()).toBe(401);
  await page.getByTestId("webhook").getByRole("button", { name: "Remove" }).click();
  expect(asked.at(-1)).toBe("Remove this webhook? CamTrack stops sending events to it.");
  await expect(page.getByTestId("webhook")).toHaveCount(0);
  page.off("dialog", onDialog);

  // 5. The manager, on a phone: only Branches, Live and Alerts; only Anna Nagar; owner pages send them to Branches.
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, baseURL: "http://127.0.0.1:5173" });
  const m = await ctx.newPage();
  const mtok = await (await request.post(`${API}/api/auth/login`, { data: { email: mgrEmail, password: "Mgr-pass-123" } })).json();
  await m.goto("/login");
  await m.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); }, mtok.access_token);
  await m.goto("/rules");
  await expect(m).toHaveURL(/\/branches$/);
  const bottom = m.getByRole("navigation", { name: "Main" }).last();
  await expect(bottom.getByRole("link")).toHaveText(["Live", "Alerts", "Branches"]);
  // On a phone each branch is a card with every figure visible; the wide table is hidden.
  await expect(m.getByTestId("branch-card")).toHaveCount(1);
  await expect(m.getByTestId("branch-card")).toBeVisible();
  await expect(m.getByTestId("branch-card")).toContainText("Anna Nagar");
  await expect(m.getByTestId("branch-card")).toContainText("Alerts sent");
  await expect(m.getByRole("region", { name: "Branch comparison" })).toBeHidden();
  await bottom.getByRole("link", { name: "Alerts" }).click();
  await expect(m.getByTestId("event-card")).toHaveCount(3);
  await expect(m.getByTestId("event-card").filter({ hasText: "T Nagar" })).toHaveCount(0);
  const evs = await (await request.get(`${API}/api/events?limit=50`, { headers: { Authorization: `Bearer ${mtok.access_token}` } })).json();
  expect(evs.events.map((e) => e.camera_name)).toEqual(Array(3).fill("Anna Nagar counter"));
  expect((await request.get(`${API}/api/alert-rules`, { headers: { Authorization: `Bearer ${mtok.access_token}` } })).status()).toBe(403);
  await a11y(m);
  await ctx.close();
  console.log("branches, branch-limited manager, API key and signed webhook verified");
});
