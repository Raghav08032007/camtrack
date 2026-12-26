import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { randomUUID } from "node:crypto";

const API = "http://127.0.0.1:5050";
const SQUARE = [{ x: .1, y: .1 }, { x: .9, y: .1 }, { x: .9, y: .9 }, { x: .1, y: .9 }];
// The shop's local time (Asia/Kolkata), as a POS export writes it.
const ist = (d) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(d);

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
  }
}

test("owner imports a POS export, reviews a listed bill, and runs the staff consent flow", async ({ page, request }) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Shop ${id}`, name: "Owner",
    email: `checks-${id}@example.com`, password: "Sup3r-secret-pass!" } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Main shop" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Shop PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Billing counter", site_id: site.id,
    rtsp_url: "rtsp://192.0.2.30:554/cam", seed_retail_zones: false } })).json();
  const zones = {};
  for (const type of ["queue", "service", "exit", "counter"]) {
    const z = await request.post(`${API}/api/cameras/${cam.id}/zones`, { headers: auth, data: { name: `${type} area`, type, polygon_json: SQUARE } });
    expect(z.status()).toBe(201);
    zones[type] = (await z.json()).id;
  }
  // Counter samples arrive through the real edge-agent API, as the shop PC sends them.
  const refundAt = new Date(Date.now() - 2 * 3600_000);
  const saleAt = new Date(Date.now() - 90 * 60_000);
  for (const [t, queue] of [[refundAt, 0], [saleAt, 1]]) {
    for (const off of [-60, 0, 60]) {
      const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: {
        camera_id: cam.id, type: "service_observation", source_uid: randomUUID(), occurred_at: new Date(t.getTime() + off * 1000).toISOString(),
        meta_json: { source: "edge_onnx", schema: "service_flow_v1", zone_id: zones.queue, queue_depth: off === 0 ? queue : 0, longest_wait_seconds: 0, counter_zone_people: 1 } } });
      expect(r.status(), await r.text()).toBeLessThan(300);
    }
  }
  const csv = `Bill No,Bill Time,Type,Amount\nR-${id},${ist(refundAt)},Refund,640\nS-${id},${ist(saleAt)},Sale,220\n`;

  await page.goto("/login");
  await page.evaluate((token) => { localStorage.setItem("ct_access_token", token); localStorage.setItem("ct_lang", "en"); }, reg.access_token);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("link", { name: "Bill & gate checks" }).click();
  await expect(page.getByRole("heading", { name: "Bill & gate checks", level: 1 })).toBeVisible();
  await expect(page.getByText("No checks yet.")).toBeVisible();

  await page.getByLabel("POS export file (CSV)").setInputFiles({ name: "bills.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Check first (nothing saved)" }).click();
  const result = page.getByTestId("pos-import-result");
  await expect(result).toContainText("Check only, nothing saved: 2 bills read, 1 listed for a look, 1 matched the camera");
  await expect(page.getByText("No checks yet.")).toBeVisible();
  await page.getByRole("button", { name: "Import and check" }).click();
  await expect(result).toContainText("Imported: 2 bills read, 1 listed for a look");

  const item = page.getByTestId("check-item");
  await expect(item).toHaveCount(1);
  await expect(item).toContainText("Cancelled bill or refund with no customer seen at the counter");
  await expect(item).toContainText(`bill R-${id}`);
  await expect(item).toContainText("No customer was seen at the counter in the 4 minutes around the bill time (3 camera checks).");
  await expect(item.getByRole("link", { name: "See the footage" })).toBeVisible();
  await item.getByLabel("Note (optional)").fill("Checked the clip");
  await item.getByRole("button", { name: "Real problem" }).click();
  await expect(page.getByText("Nothing waiting: every listed check is marked.")).toBeVisible();
  await expect(page.getByRole("row", { name: /Cancelled bill or refund/ })).toContainText("100%");
  const listed = await (await request.get(`${API}/api/exceptions?show=listed`, { headers: auth })).json();
  expect(listed.items[0].review_status).toBe("confirmed");
  expect(listed.items[0].review_notes).toBe("Checked the clip");
  await a11y(page);
  console.log("POS import, review and precision verified");

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("link", { name: "Staff & consent" }).first().click();
  await expect(page.getByRole("heading", { name: "Staff & consent", level: 1 })).toBeVisible();
  await expect(page.getByTestId("consent-notice")).toContainText("does not recognise faces");
  await page.getByLabel("Show the notice in").selectOption("ta");
  await expect(page.getByTestId("consent-notice")).toHaveAttribute("lang", "ta");
  await expect(page.getByText("This translation still needs a native speaker's review.")).toBeVisible();

  await page.getByLabel("Name").fill("Meena");
  await page.getByLabel("Badge or QR code").fill(`b-${id}`);
  await page.getByRole("button", { name: "Add to roster" }).click();
  const member = page.getByTestId("staff-member").filter({ hasText: "Meena" });
  await expect(member).toContainText("Has not agreed");
  await expect(member.getByRole("button", { name: "Check in" })).toHaveCount(0);
  await member.getByRole("button", { name: "Record consent" }).click();
  await member.getByLabel("How did they agree?").selectOption("signed_form");
  await member.getByLabel("Notice language they read").selectOption("ta");
  await member.getByRole("button", { name: "Save consent" }).click();
  await expect(member).toContainText("Agreed");
  await expect(member).toContainText("Signed paper form");
  await member.getByRole("button", { name: "Check in" }).click();
  await expect(member.getByRole("button", { name: "Check out" })).toBeVisible();
  await expect(page.getByText(/Meena · .*–now/)).toBeVisible();
  await a11y(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await member.getByRole("button", { name: "Withdraw consent" }).click();
  await expect(member).toContainText("deletes all of their check-in records");
  await member.getByRole("button", { name: "Withdraw and delete records" }).click();
  await expect(member).toContainText("Withdrew consent");
  await expect(member).toContainText("1 check-in records deleted.");
  await expect(member.getByRole("button", { name: "Check in" })).toHaveCount(0);
  const roster = await (await request.get(`${API}/api/staff/roster`, { headers: auth })).json();
  expect(roster.roster[0].consent_granted).toBe(false);
  expect(roster.roster[0].consent_withdrawn_at).toBeTruthy();
  expect((await (await request.get(`${API}/api/staff/shift-summary`, { headers: auth })).json()).summaries).toEqual([]);
  console.log("Staff consent given, used and withdrawn with records deleted");
});
