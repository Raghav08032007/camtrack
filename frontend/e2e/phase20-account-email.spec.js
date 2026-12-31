import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { spawn } from "node:child_process";
import path from "node:path";
import { settle } from "./settle.js";

// Confirming a new owner's email and choosing a new password, through the screens. This needs a server that can send
// email, which would ask every other test's owner for a code, so this file starts its own backend with a stand-in mail
// server and sends the page's API calls there. The emails are read from the stand-in; nothing is delivered anywhere.
const API = "http://127.0.0.1:5072";
const SIDE = "http://127.0.0.1:5073";
const OLD = "Old-password-1";
const NEW = "New-password-2";
const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
let backend;

test.beforeAll(async () => {
  backend = spawn(py, [path.join(root, "scripts", "e2e_backend.py")], { stdio: "ignore",
    env: { ...process.env, E2E_MAIL: "1", E2E_BACKEND_PORT: "5072", E2E_FAKE_TELEGRAM_PORT: "5073" } });
  await expect(async () => expect((await fetch(`${API}/api/health`)).ok).toBe(true)).toPass({ timeout: 60_000 });
});
test.afterAll(() => backend?.kill());

const ownServer = (page) => page.route(/^http:\/\/127\.0\.0\.1:5173\/api\//, (route) =>
  route.continue({ url: route.request().url().replace("http://127.0.0.1:5173", API) }));

async function mailTo(address, count = 1) {
  let found = [];
  await expect(async () => {
    found = (await (await fetch(`${SIDE}/_mail`)).json()).mail.filter((m) => m.to.includes(address));
    expect(found.length).toBeGreaterThanOrEqual(count);
  }).toPass({ timeout: 15_000 });
  return found[found.length - 1];
}
const codeIn = (mail) => mail.text.match(/\b\d{6}\b/)[0];
const linkIn = (mail) => mail.text.match(/http:\S+\/reset-password#\S+/)[0];

async function a11y(page) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    await settle(page);
    const scan = await new AxeBuilder({ page }).analyze();
    expect(scan.violations.filter((v) => ["serious", "critical"].includes(v.impact))).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
}

async function signUp(page, email) {
  await page.goto("/register");
  await page.getByLabel("Shop or business name").fill("Email Shop");
  await page.getByLabel("Your name").fill("Owner");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(OLD);
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page.getByRole("heading", { name: "Confirm your email" })).toBeVisible();
}

async function signIn(page, email, password) {
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("a new owner confirms the email, forgets the password, and the new one signs out other devices", async ({ page, browser }) => {
  page.setDefaultTimeout(15_000);
  await ownServer(page);
  const email = `owner-${Date.now()}@example.com`;
  await signUp(page, email);
  await expect(page.getByText(`We sent a 6-digit code to ${email}`)).toBeVisible();
  await a11y(page);

  // Nothing else opens before the code, also after a reload
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Confirm your email" })).toBeVisible();
  const code = codeIn(await mailTo(email));
  await page.getByLabel("Code from the email").fill(code === "111111" ? "222222" : "111111");
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(/not the code in the newest email/);
  await page.getByRole("button", { name: "Send a new code" }).click(); // too soon after the first
  await expect(page.getByRole("button", { name: /Send a new code in \d+ s/ })).toBeDisabled();
  await page.getByLabel("Code from the email").fill(code);
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Confirm your email" })).toBeHidden();
  await expect(page.getByRole("navigation").first()).toBeVisible();

  // On another device: forgotten password
  const other = await (await browser.newContext()).newPage();
  other.setDefaultTimeout(15_000);
  await ownServer(other);
  await other.goto("/login");
  await other.getByRole("link", { name: "Forgot password?" }).click();
  await expect(other.getByLabel("Email", { exact: true })).toBeVisible();
  await a11y(other);
  await other.getByLabel("Email", { exact: true }).fill(email);
  await other.getByRole("button", { name: "Send the link" }).click();
  await expect(other.getByRole("status")).toContainText(`If ${email} has a CamTrack account`);
  const link = linkIn(await mailTo(email, 2));
  await other.goto(link);
  await expect(other.getByLabel("New password")).toBeVisible();
  await expect(other).toHaveURL(/\/reset-password$/); // the secret has left the address bar
  await a11y(other);
  await other.getByLabel("New password").fill(NEW);
  await other.getByRole("button", { name: "Save new password" }).click();
  await expect(other.getByRole("status")).toContainText("Your password is changed");
  await mailTo(email, 3); // "your password was changed"

  // The first device is signed out and told why; the old password is refused, the new one works
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByRole("status")).toContainText("You were signed out");
  await a11y(page);
  await signIn(page, email, OLD);
  await expect(page.getByRole("alert")).toBeVisible();
  await signIn(page, email, NEW);
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByRole("navigation").first()).toBeVisible();

  // The link works once
  await other.goto("about:blank");
  await other.goto(link);
  await other.getByLabel("New password").fill("Another-one-3");
  await other.getByRole("button", { name: "Save new password" }).click();
  await expect(other.getByRole("alert")).toContainText("does not work any more");
  await expect(other.getByRole("link", { name: "Ask for a new link" })).toBeVisible();
  await a11y(other);
  await other.context().close();
});

test("an email that cannot be sent is said at once, and a wrong address can be corrected", async ({ page }) => {
  page.setDefaultTimeout(15_000);
  await ownServer(page);
  const id = Date.now();
  await fetch(`${SIDE}/_mail/refuse`);
  await signUp(page, `typo-${id}@example.com`);
  await expect(page.getByText(/We could not send an email to typo-/)).toBeVisible();
  await fetch(`${SIDE}/_mail/accept`);
  await page.getByRole("button", { name: "Wrong address? Change it" }).click();
  await a11y(page);
  await page.getByLabel("Correct email address").fill(`right-${id}@example.com`);
  await page.getByRole("button", { name: "Send the code there" }).click();
  await expect(page.getByRole("status")).toContainText(`right-${id}@example.com`);
  await page.getByLabel("Code from the email").fill(codeIn(await mailTo(`right-${id}@example.com`)));
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Confirm your email" })).toBeHidden();
});

test("Tamil and Hindi screens fit, and a server without email says whom to ask", async ({ page }) => {
  page.setDefaultTimeout(15_000);
  for (const [lang, title] of [["ta", "புதிய கடவுச்சொல்லைத் தேர்ந்தெடுங்கள்"], ["hi", "नया पासवर्ड चुनें"]]) {
    await page.goto("/login");
    await page.evaluate((l) => localStorage.setItem("ct_lang", l), lang);
    for (const url of ["/login", "/reset-password#abc"]) {
      await page.goto("about:blank");
      await page.goto(url);
      if (url !== "/login") await expect(page.getByRole("heading", { name: title })).toBeVisible();
      await a11y(page);
    }
  }
  await page.evaluate(() => localStorage.setItem("ct_lang", "en"));
  await page.goto("/forgot-password"); // the shared backend has no mail server
  await expect(page.getByRole("status")).toContainText("does not send email");
});
