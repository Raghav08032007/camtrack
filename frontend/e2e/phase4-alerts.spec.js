// Phase 4 in a real browser: the owner connects Telegram (token, "Find my chat ID"), writes an alert rule on the
// Alert rules page, an alert arrives from the edge agent with its photo and clip, and the message the server sends
// carries the photo, the rule's name and the clip. The owner sees "Alerts sent" on the event, rates it a false
// alarm, the rule's numbers count it, and the daily report matches the Events page for the same window.
// Telegram here is a local stand-in for the Bot API (scripts/e2e_backend.py), not delivery to a phone: the time
// measured is event -> server sending to the Bot API, without Telegram's own network and phone delivery.
import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = "http://127.0.0.1:5050";
const TG = "http://127.0.0.1:5061";
const FIX = path.join(process.cwd(), "e2e", "fixtures");
const media = (name, mimeType) => ({ name, mimeType, buffer: fs.readFileSync(path.join(FIX, name)) });
const TOKEN = "123456789:AAE2E_test_token_not_real_ABCDEFGH";

test("rule-based alert reaches Telegram with photo, rule and clip, and the report matches the event log", async ({ page, request }) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Alert Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("Alert Owner");
  await page.getByPlaceholder("Email").fill(`alerts${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);
  const token = await page.evaluate(() => localStorage.getItem("ct_access_token"));
  const auth = { Authorization: `Bearer ${token}` };

  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Alert Branch" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Alert PC" } })).json();
  const agent = { "X-API-Key": paired.api_key };
  const camRes = await request.post(`${API}/api/cameras`, { headers: auth,
    data: { name: "Back door", rtsp_url: "rtsp://192.168.1.64:554/Streaming/Channels/101", site_id: site.id } });
  expect(camRes.status()).toBe(201);
  const cam = await camRes.json();

  // 1. Telegram: token, then "Find my chat ID" picks the chat that messaged the bot
  await page.goto("/settings");
  await page.getByPlaceholder("Bot Token (encrypted)").fill(TOKEN);
  await page.getByRole("button", { name: "Save Alert Settings" }).click();
  await expect(page.getByText("Alert settings saved.")).toBeVisible();
  await page.getByText("How to connect Telegram").click();
  await page.getByRole("button", { name: "Find my chat ID" }).click();
  await page.getByRole("button", { name: /Use E2E Owner \(private, 424242\)/ }).click();
  await expect(page.getByPlaceholder("Telegram Chat ID")).toHaveValue("424242");
  await page.getByRole("button", { name: "Save Alert Settings" }).click();
  await expect(page.getByText("Alert settings saved.")).toBeVisible();

  // 2. A rule on the Alert rules page: intrusions on the back door, high and above
  await page.goto("/alerts");
  await expect(page.getByText("Ready · medium and above")).toBeVisible();
  await page.getByRole("button", { name: "New rule" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit alert rule" });
  await dialog.getByLabel("Name").fill("Back door after hours");
  await dialog.getByLabel("Someone in a watched area").check();
  await dialog.getByLabel("Back door").check();
  await dialog.getByLabel("How serious, at least").selectOption("high");
  await dialog.getByRole("button", { name: "Save rule" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId("rule-list")).toContainText("Back door after hours");
  await expect(page.getByTestId("rule-list")).toContainText("Someone in a watched area · Back door · high and above · any time");

  // 3. An alert arrives with photo and clip; the server sends it to the (stand-in) Bot API in the background
  const before = (await (await request.get(`${TG}/_received`)).json()).received.length;
  const occurred = Date.now() - 1000;
  const res = await request.post(`${API}/api/edge/events`, { headers: agent, multipart: {
    payload: JSON.stringify({ camera_id: cam.id, type: "intrusion", severity: "high", occurred_at: new Date(occurred).toISOString() }),
    snapshot: media("snapshot.jpg", "image/jpeg"), clip: media("clip.webm", "video/webm") } });
  expect(res.status()).toBe(201);
  const evt = (await res.json()).event;
  let calls = [];
  await expect.poll(async () => {
    calls = (await (await request.get(`${TG}/_received`)).json()).received.slice(before);
    return calls.map((c) => c.method);
  }, { timeout: 20_000 }).toEqual(["sendPhoto", "sendDocument"]);
  const [photo, doc] = calls;
  expect(photo.fields.chat_id).toBe("424242");
  expect(photo.fields.photo.bytes).toBe(fs.statSync(path.join(FIX, "snapshot.jpg")).size);
  expect(photo.fields.caption).toContain("[HIGH] Someone in a watched area");
  expect(photo.fields.caption).toContain("Camera: Back door");
  expect(photo.fields.caption).toContain("Rule: Back door after hours");
  expect(photo.fields.caption).toContain(`/events?event=${evt.id}`);
  expect(doc.fields.document).toEqual({ file: `clip_${evt.id}.webm`, bytes: fs.statSync(path.join(FIX, "clip.webm")).size });
  console.log(`event -> stand-in Bot API: photo ${((photo.at * 1000 - occurred) / 1000).toFixed(2)} s, clip ${((doc.at * 1000 - occurred) / 1000).toFixed(2)} s after the event`);

  // 4. The event shows which rule sent it where; the starter rule did not send it twice
  await page.goto(`/events?event=${evt.id}`);
  const sent = page.getByTestId("alerts-sent");
  await expect(sent).toContainText("rule “Back door after hours”");
  await expect(sent).toContainText(/sent \d+\.\d s after the event/);
  await expect(sent).toContainText("not repeated: another rule already sent it here");

  // 5. A false-alarm rating shows up in the rule's numbers
  const rated = page.waitForResponse((r) => r.url().includes("/feedback") && r.request().method() === "PATCH" && r.ok());
  await page.getByRole("dialog", { name: "Event details" }).getByRole("button", { name: "False alarm" }).click();
  await rated;
  await page.goto("/alerts");
  const ruleCard = page.getByTestId("rule-list").locator("li", { hasText: "Back door after hours" });
  await expect(ruleCard).toContainText("Alerts sent1");
  await expect(ruleCard).toContainText("Correct / false alarm0 / 1");
  await expect(page.getByTestId("delivery-log")).toContainText(`Event ${evt.id}`);

  // 6. The daily report's total is the Events page's total for the same window
  await request.post(`${API}/api/edge/events`, { headers: agent, data: { camera_id: cam.id, type: "loitering", severity: "medium" } });
  await page.goto("/reports");
  const total = page.getByTestId("period-total");
  await expect(total).toHaveText("2");
  await page.getByRole("link", { name: "Open these events" }).click();
  await expect(page).toHaveURL(/\/events\?start=/);
  await expect(page.getByTestId("events-count")).toHaveText("Showing 2 of 2 events");
});
