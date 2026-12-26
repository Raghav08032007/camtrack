import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { randomUUID } from "node:crypto";

// Phase 10: plain-language search on Alerts & Clips, and the Vehicles page. Vehicle events arrive through the real
// edge-agent API. No plate reader is installed, so the plate text below stands in for a reader's output: this tests
// what CamTrack does with a plate read, not how well a model reads plates.
const API = "http://127.0.0.1:5050";
const SQUARE = [{ x: .1, y: .1 }, { x: .9, y: .1 }, { x: .9, y: .9 }, { x: .1, y: .9 }];

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
  }
}

test("owner turns on plate reading, keeps a watch list, and searches in plain words", async ({ page, request }) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Yard ${id}`, name: "Owner",
    email: `vehicles-${id}@example.com`, password: "Sup3r-secret-pass!" } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Warehouse" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Gate PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Main gate", site_id: site.id,
    rtsp_url: "rtsp://192.0.2.40:554/cam", seed_retail_zones: false } })).json();
  expect((await request.post(`${API}/api/cameras/${cam.id}/zones`, { headers: auth,
    data: { name: "Gate lane", type: "gate", polygon_json: SQUARE } })).status()).toBe(201);
  const vehicle = async (label, plate, minutesAgo, track) => {
    const meta = { label, track_id: track, source: "edge_onnx", ...(plate ? { plate_text: plate, plate_confidence: 0.9 } : {}) };
    const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: {
      camera_id: cam.id, type: "vehicle_gate_entry", severity: "low", source_uid: randomUUID(),
      occurred_at: new Date(Date.now() - minutesAgo * 60_000).toISOString(), meta_json: meta } });
    expect(r.status(), await r.text()).toBe(201);
  };

  await page.goto("/login");
  await page.evaluate((token) => { localStorage.setItem("ct_access_token", token); localStorage.setItem("ct_lang", "en"); }, reg.access_token);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("link", { name: "Vehicles" }).click();
  await expect(page.getByRole("heading", { name: "Vehicles", level: 1 })).toBeVisible();
  await expect(page.getByTestId("plate-reading")).toContainText("Plate reading is off.");
  await expect(page.getByTestId("plate-reading")).toContainText("does not include a plate reader yet");

  // A plate sent while reading is off is deleted before it is saved.
  await vehicle("truck", "TN09AB1234", 50, 1);
  await page.reload();
  await expect(page.getByTestId("vehicle-visit")).toHaveCount(1);
  await expect(page.getByTestId("vehicle-visit")).toContainText("not read");

  await page.getByRole("button", { name: "Turn plate reading on" }).click();
  await expect(page.getByTestId("plate-reading")).toContainText("Plate reading is on.");

  await page.getByLabel("Plate number").fill("ka 01 mn 0007");
  await page.getByLabel("List", { exact: true }).selectOption("watch");
  await page.getByLabel("Name or note").fill("Unpaid supplier");
  await page.getByRole("button", { name: "Add to list" }).click();
  await expect(page.getByTestId("vehicle-list-entry")).toContainText("KA 01 MN 0007");

  await vehicle("truck", "TNO9AB1Z34", 30, 2);  // look-alike characters, as a reader might return them
  await vehicle("truck", "KA01MN0007", 20, 3);
  await vehicle("motorcycle", null, 10, 4);
  await page.reload();
  await expect(page.getByTestId("vehicle-visit")).toHaveCount(4);
  await expect(page.getByRole("row", { name: /TN 09 AB 1234/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /KA 01 MN 0007/ })).toContainText("Watch list: Unpaid supplier");
  await expect(page.getByText("Plates read:")).toContainText("2 of 4");
  await a11y(page);
  const watch = await (await request.get(`${API}/api/events?types=vehicle_watchlist_match`, { headers: auth })).json();
  expect(watch.total).toBe(1);
  console.log("plate reading switch, watch list and visits verified");

  // Plain-language search on Alerts & Clips
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/events");
  await page.getByLabel("Search in plain words").fill("trucks at main gate");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page).toHaveURL(/q=trucks/);
  const results = page.getByTestId("search-results");
  await expect(results.getByTestId("search-chip")).toHaveText(["Vehicle at the gate or Vehicle waiting at the gate", "truck", "Camera Main gate"]);
  await expect(page.getByTestId("search-total")).toContainText("3 events found");
  const first = page.getByTestId("search-result").first();
  await first.getByRole("button", { name: "Right" }).click();
  await expect(first.getByRole("button", { name: "Right" })).toHaveAttribute("aria-pressed", "true");
  await expect(results).toContainText("so far 100% right of 1 marked");
  await a11y(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByLabel("Search in plain words").fill("purple elephant");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByTestId("search-skipped")).toContainText("“purple”, “elephant”");
  await expect(page.getByTestId("search-total")).toContainText("0 events found");
  await page.getByRole("button", { name: "Clear search" }).click();
  await expect(page.getByTestId("event-card").first()).toBeVisible();
  console.log("plain-language search and owner marks verified");
});
