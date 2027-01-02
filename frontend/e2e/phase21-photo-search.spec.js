import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

// Searching in alert photos, in the browser. The server's answers for this are given by the test, so it runs without the 420 MB
// of models; the search itself is tested in tests/test_phase21_picture_search.py.
const API = "http://127.0.0.1:5050";
const PHOTO = readFileSync(new URL("./fixtures/snapshot.jpg", import.meta.url));

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  }
}

async function shop(request, page, lang = "en") {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Photo ${id}`, name: "Owner",
    email: `photo-${id}@example.com`, password: "Sup3r-secret-pass!" } })).json();
  await page.goto("/login");
  await page.evaluate(([token, l]) => { localStorage.setItem("ct_access_token", token); localStorage.setItem("ct_lang", l); }, [reg.access_token, lang]);
  return { Authorization: `Bearer ${reg.access_token}` };
}

test("owner turns on searching in photos, sees results, rates one and turns it off", async ({ page, request }) => {
  const auth = await shop(request, page);
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Shop" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Counter", site_id: site.id,
    rtsp_url: "rtsp://192.0.2.40:554/cam", seed_retail_zones: false } })).json();
  const up = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, multipart: {
    payload: JSON.stringify({ camera_id: cam.id, type: "intrusion", severity: "high", source_uid: randomUUID(),
      occurred_at: new Date().toISOString(), meta_json: { source: "edge_onnx" } }),
    snapshot: { name: "s.jpg", mimeType: "image/jpeg", buffer: PHOTO } } });
  expect(up.status(), await up.text()).toBe(201);
  const event = (await (await request.get(`${API}/api/events`, { headers: auth })).json()).events[0];
  expect(event.snapshot_url).toBeTruthy();

  let enabled = false, mark = null;
  const status = () => ({ installed: true, enabled, photos: 1, ready: enabled ? 1 : 0, waiting: 0 });
  await page.route("**/api/search/pictures/status", (r) => r.fulfill({ json: status() }));
  await page.route("**/api/search/pictures/settings", (r) => { enabled = r.request().postDataJSON().enabled; return r.fulfill({ json: status() }); });
  await page.route("**/api/search/pictures?*", (r) => {
    const q = new URL(r.request().url()).searchParams.get("q");
    const events = q.includes("courier") ? [{ ...event, label: "Person in area", text_found: "SPEED COURIER", search_mark: mark }] : [];
    return r.fulfill({ json: { query: q, words: q, chips: [], checked: 1, capped: false, events } });
  });
  await page.route("**/api/search/feedback", (r) => { mark = r.request().postDataJSON().relevant; return r.continue(); });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/events?q=speed%20courier");
  const box = page.getByTestId("photo-results");
  await expect(box).toContainText("no photo goes to another company");
  await expect(page.getByTestId("photo-result")).toHaveCount(0);
  await a11y(page);
  await box.getByRole("button", { name: "Turn on searching in photos" }).click();
  const hit = page.getByTestId("photo-result");
  await expect(hit).toHaveCount(1);
  await expect(hit).toContainText("SPEED COURIER");
  await expect(hit.locator("img")).toBeVisible();
  await a11y(page);
  await hit.getByRole("button", { name: "Right" }).click();
  await expect(hit.getByRole("button", { name: "Right" })).toHaveAttribute("aria-pressed", "true");
  await hit.getByRole("button", { name: /Person in area/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.goto("/events?q=an%20elephant");
  await expect(page.getByTestId("photos-count")).toHaveText("No photo fits “an elephant”.");
  page.once("dialog", (d) => d.dismiss());
  await box.getByRole("button", { name: "Turn off searching in photos" }).click();
  expect(enabled).toBe(true);
  page.once("dialog", (d) => d.accept());
  await box.getByRole("button", { name: "Turn off searching in photos" }).click();
  await expect(box.getByRole("button", { name: "Turn on searching in photos" })).toBeVisible();
  expect(enabled).toBe(false);
});

test("in Tamil and Hindi, and nothing shown when the server does not have it", async ({ page, request }) => {
  await shop(request, page, "ta");
  await page.route("**/api/search/pictures/status", (r) => r.fulfill({ json: { installed: true, enabled: false, photos: 0, ready: 0, waiting: 0 } }));
  for (const [lang, words] of [["ta", "படங்களில் தேடுவதை இயக்கு"], ["hi", "तस्वीरों में खोज चालू करें"]]) {
    await page.evaluate((l) => localStorage.setItem("ct_lang", l), lang);
    await page.goto("/events?q=car");
    await expect(page.getByRole("button", { name: words })).toBeVisible();
    await a11y(page);
  }
  await page.unroute("**/api/search/pictures/status");
  await page.route("**/api/search/pictures/status", (r) => r.fulfill({ json: { installed: false, enabled: false, photos: 0, ready: 0, waiting: 0 } }));
  await page.reload();
  await expect(page.getByTestId("search-results")).toBeVisible();
  await expect(page.getByTestId("photo-results")).toHaveCount(0);
});

test("the old ClearCam address leads to Recording tools", async ({ page, request }) => {
  await shop(request, page);
  await page.goto("/clearcam");
  await expect(page).toHaveURL(/\/recording-tools$/);
  await expect(page.getByText("Recording tools", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: /24-Hour NVR Event Timeline/ })).toBeVisible();
});
