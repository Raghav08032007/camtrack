import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { createHmac } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// Phase 12, through the owner's screens: two-step sign-in, the privacy section (summary, data copy, deleting footage,
// audit log), the pricing page with no prices set, and closing the account. Alerts with real photo and clip files
// arrive through the edge-agent API.
const API = "http://127.0.0.1:5050";
const FIX = path.join(process.cwd(), "e2e", "fixtures");
const media = (name, mimeType) => ({ name, mimeType, buffer: fs.readFileSync(path.join(FIX, name)) });
const PASSWORD = "Sup3r-secret-pass!";

function totp(secret, at = Date.now()) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 1000 / 30)));
  const h = createHmac("sha1", key).update(counter).digest();
  const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
  }
}

async function signIn(page, email, code) {
  await page.goto("/login");
  await page.evaluate(() => { localStorage.clear(); localStorage.setItem("ct_lang", "en"); });
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  if (code) {
    await expect(page.getByLabel("Authenticator code")).toBeVisible();
    await page.getByLabel("Authenticator code").fill(code);
    await page.getByRole("button", { name: "Verify" }).click();
  }
  await expect(page).not.toHaveURL(/\/login/);
}

test("owner turns on sign-in codes, uses the privacy tools, sees no invented prices, and closes the account", async ({ page, request }) => {
  test.setTimeout(240_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const email = `privacy-${id}@example.com`;
  const shop = `Privacy Shop ${id}`;
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: shop, name: "Owner",
    email, password: PASSWORD } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = await (await request.post(`${API}/api/sites`, { headers: auth, data: { name: "Main" } })).json();
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Shop PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "Door", site_id: site.id,
    rtsp_url: "rtsp://192.0.2.60:554/cam", seed_retail_zones: false } })).json();
  const when = new Date(Date.now() - 10 * 60_000);
  for (let i = 0; i < 2; i += 1) {
    const r = await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, multipart: {
      payload: JSON.stringify({ camera_id: cam.id, type: "intrusion", severity: "high", occurred_at: new Date(when.getTime() + i * 1000).toISOString() }),
      snapshot: media("snapshot.jpg", "image/jpeg"), clip: media("clip.webm", "video/webm") } });
    expect(r.status(), await r.text()).toBe(201);
  }

  // 1. Pricing: no prices are written in the app, so the page says so.
  await page.goto("/pricing");
  await expect(page.getByText("Prices not set yet")).toBeVisible();
  await expect(page.getByText(/₹\s?\d/)).toHaveCount(0);

  // 2. Two-step sign-in: set up in Settings, then the next sign-in asks for the code.
  await signIn(page, email);
  await page.goto("/settings");
  const mfa = page.getByTestId("mfa-settings");
  await mfa.getByRole("button", { name: "Turn on" }).click();
  const secret = (await mfa.locator("code").innerText()).trim();
  await expect(mfa.getByRole("img", { name: /QR code/ })).toBeVisible();
  await mfa.getByLabel("6-digit code").fill(totp(secret));
  await mfa.getByRole("button", { name: "Confirm and turn on" }).click();
  await expect(mfa.getByText("Sign-in codes are on.")).toBeVisible();
  await expect(mfa.getByText("Status: On")).toBeVisible();

  await signIn(page, email, totp(secret, Date.now() + 30_000)); // the next code (the first one is used up)
  await page.goto("/settings");

  // 3. Privacy: the summary counts the 4 stored files, a data copy downloads, footage is deleted, all audit-logged.
  const priv = page.getByTestId("privacy-settings");
  await expect(priv.getByTestId("privacy-summary")).toContainText("4 files");
  const download = page.waitForEvent("download");
  await priv.getByRole("button", { name: "Download my data" }).click();
  const file = await download;
  const copy = JSON.parse(fs.readFileSync(await file.path(), "utf-8"));
  expect(copy.tables.cameras.map((c) => c.name)).toEqual(["Door"]);
  expect(JSON.stringify(copy)).not.toMatch(/password_hash|rtsp_url_encrypted|mfa_secret|gAAAA/);

  // the shop's time zone (Asia/Kolkata, UTC+05:30) in the form a datetime-local field takes
  const local = (d) => new Date(d.getTime() + 330 * 60_000).toISOString().slice(0, 16);
  const del = priv.getByTestId("delete-footage");
  await del.getByLabel("From").fill(local(new Date(when.getTime() - 60_000)));
  await del.getByLabel("To").fill(local(new Date(when.getTime() + 60_000)));
  await del.getByLabel("Camera").selectOption({ label: "Door" });
  page.once("dialog", (d) => d.accept());
  await del.getByRole("button", { name: "Delete footage" }).click();
  await expect(del.getByText("Deleted 4 file(s) from 2 alert(s).")).toBeVisible();
  await expect(priv.getByTestId("privacy-summary")).toContainText("0 files");

  const log = priv.getByTestId("audit-log");
  await expect(log).toContainText("FOOTAGE_DELETED");
  await expect(log).toContainText("DATA_EXPORTED");
  await expect(log).toContainText("MFA_LOGIN");
  await log.getByLabel("Show").selectOption({ label: "footage deleted" });
  await expect(log.locator("li")).toHaveCount(1);
  await a11y(page);

  // 4. Close the account: name and password asked; afterwards the old session and the login stop working.
  await page.setViewportSize({ width: 1440, height: 900 });
  const close = priv.getByTestId("close-account");
  await expect(close.getByRole("button", { name: /Close account/ })).toBeDisabled();
  await close.getByLabel(/Type the shop name/).fill(shop);
  await close.getByLabel("Your password").fill(PASSWORD);
  page.once("dialog", (d) => d.accept());
  await close.getByRole("button", { name: /Close account/ }).click();
  await expect(page).toHaveURL(/\/login/);
  expect((await request.get(`${API}/api/cameras`, { headers: auth })).status()).toBe(401);
  expect((await request.post(`${API}/api/auth/login`, { data: { email, password: PASSWORD } })).status()).toBe(401);
});
