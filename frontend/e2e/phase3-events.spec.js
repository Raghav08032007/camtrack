// Phase 3 Events screen, in a real browser: search by camera, type, severity and time (in the owner's own
// time zone), paging past the first 30 results, the day timeline, and clip playback.
// The alerts are posted by the test through the edge-agent API with small committed media files
// (e2e/fixtures): a WebM (VP8) clip that browsers play and an MPEG-4 Part 2 (mp4v) clip that they cannot.
import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const FIX = path.join(process.cwd(), "e2e", "fixtures");
const media = (name, mimeType) => ({ name, mimeType, buffer: fs.readFileSync(path.join(FIX, name)) });
const pad = (n) => String(n).padStart(2, "0");
const localInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

test("owner finds alerts by camera, type, severity and time, pages through them and plays clips", async ({ page, request }) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Search Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("Search Owner");
  await page.getByPlaceholder("Email").fill(`search${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const auth = { Authorization: `Bearer ${token}` };

  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Search Branch" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Search PC" } })).json();
  const agent = { "X-API-Key": paired.api_key };
  const addCam = async (name, ip) => {
    const res = await request.post(`${API}/api/cameras`, { headers: auth,
      data: { name, rtsp_url: `rtsp://${ip}:554/Streaming/Channels/101`, site_id: site.id } });
    expect(res.status()).toBe(201);
    return res.json();
  };
  const door = await addCam("Front door", "192.168.1.64");
  const stock = await addCam("Stock room", "192.168.1.65");

  const now = Date.now();
  const post = async (cam, type, severity, at, files = {}) => {
    const res = await request.post(`${API}/api/edge/events`, { headers: agent, multipart: {
      payload: JSON.stringify({ camera_id: cam.id, type, severity, occurred_at: new Date(at).toISOString() }), ...files } });
    expect(res.status()).toBe(201);
  };
  // 31 high alerts on the door in the last minute, 2 medium ones in the stock room 5 minutes ago,
  // and two alerts with clips: one the browser can play and one it cannot.
  for (let i = 0; i < 31; i += 1) await post(door, "intrusion", "high", now - 60_000 + i * 1000);
  await post(stock, "loitering", "medium", now - 300_000);
  await post(stock, "loitering", "medium", now - 299_000);
  await post(door, "after_hours", "medium", now - 20_000,
    { snapshot: media("snapshot.jpg", "image/jpeg"), clip: media("clip.webm", "video/webm") });
  await post(door, "fall_assistive_experimental", "low", now - 10_000, { clip: media("clip_mp4v.mp4", "video/mp4") });

  await page.goto("/events");
  const count = page.getByTestId("events-count");

  // paging: 30 per page, then the rest
  await expect(count).toHaveText("Showing 30 of 35 events");
  await page.getByRole("button", { name: "Load more" }).click();
  await expect(count).toHaveText("Showing 35 of 35 events");
  await expect(page.getByTestId("event-card")).toHaveCount(35);
  await expect(page.getByRole("button", { name: "Load more" })).toHaveCount(0);

  // the type list holds only types that happened, with plain names and counts
  const typeOptions = await page.locator("#f-type option").allInnerTexts();
  expect(typeOptions).toEqual(expect.arrayContaining([
    "Someone in a watched area (31)", "Someone waiting too long (2)", "Movement after hours (1)", "Possible fall (experimental) (1)"]));
  expect(typeOptions).toHaveLength(5); // plus "Everything"

  await page.locator("#f-camera").selectOption({ label: "Stock room" });
  await expect(count).toHaveText("Showing 2 of 2 events");
  await page.locator("#f-camera").selectOption({ label: "All cameras" });
  await page.locator("#f-type").selectOption("intrusion");
  await expect(count).toHaveText("Showing 30 of 31 events");
  await page.locator("#f-type").selectOption("");
  await page.locator("#f-sev").selectOption("medium");
  await expect(count).toHaveText("Showing 3 of 3 events");
  await page.locator("#f-sev").selectOption("");

  // time search uses the owner's local time: "from 2 minutes ago" leaves out the stock-room alerts (5 minutes ago)
  await page.locator("#f-from").fill(localInput(new Date(now - 120_000)));
  await expect(count).toHaveText("Showing 30 of 33 events");
  await page.getByRole("button", { name: "Yesterday" }).click();
  await expect(page.getByText("No events match these filters.")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(count).toHaveText(/ of 35 events$/); // back to everything (pages already loaded stay loaded)

  // day timeline: the door row shows its status and its alerts; a marker opens the alert
  await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Timeline" }).click();
  const doorRow = page.getByTestId(`timeline-row-${door.id}`);
  await expect(doorRow.locator('[title^="online:"]').first()).toBeAttached(); // an alert just now marked it online
  await expect(doorRow.getByRole("button", { name: /^Someone in a watched area at / })).toHaveCount(31);
  await expect(page.getByTestId(`timeline-row-${stock.id}`).getByRole("button", { name: /^Someone waiting too long at / })).toHaveCount(2);

  // markers sit close together on a 24-hour bar, so open them from the keyboard (as a keyboard user would)
  await doorRow.getByRole("button", { name: /^Movement after hours at / }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Event details" });
  const clip = dialog.getByTestId("event-clip");
  await expect(clip).toBeVisible();
  await expect.poll(() => clip.evaluate((v) => v.readyState), { timeout: 15_000 }).toBeGreaterThanOrEqual(2);
  expect(await clip.evaluate((v) => [v.error, v.videoWidth, v.videoHeight])).toEqual([null, 320, 180]);
  await dialog.getByRole("button", { name: "Close" }).click();

  await doorRow.getByRole("button", { name: /^Possible fall \(experimental\) at / }).focus();
  await page.keyboard.press("Enter");
  const fallback = page.getByRole("dialog", { name: "Event details" }).getByRole("alert");
  await expect(fallback).toContainText("This browser cannot play this clip.");
  await expect(fallback.getByRole("link", { name: "Download it" })).toHaveAttribute("download", /\.mp4$/);
});
