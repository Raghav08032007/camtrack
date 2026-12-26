import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./settle.js";
import { randomUUID } from "node:crypto";

// Phase 11: the owner's app on phones. Several phone and tablet sizes x every main page: nothing scrolls sideways,
// the bottom bar is there, every control is at least 24 x 24 px (WCAG 2.2 AA, 2.5.8) and axe finds no serious issue.
// Also: installable (manifest + icons that really are PNGs of the stated size), service worker, offline notice and
// the data-saver choice being remembered. Browser emulation of phone sizes, not real phones.
const API = "http://127.0.0.1:5050";
const SIZES = [
  { name: "small Android", width: 360, height: 740 },
  { name: "iPhone 13/14", width: 390, height: 844 },
  { name: "Pixel 7", width: 412, height: 915 },
  { name: "tablet", width: 768, height: 1024 },
];
const PAGES = ["/", "/live", "/events", "/reports", "/rules", "/branches", "/sites", "/settings"];

function pngSize(buf) {
  expect(buf.subarray(1, 4).toString("latin1")).toBe("PNG");
  return [buf.readUInt32BE(16), buf.readUInt32BE(20)];
}

test("every main page works at phone and tablet sizes, and the app is installable", async ({ page, request, context }) => {
  test.setTimeout(240_000);
  page.setDefaultTimeout(15_000);
  const id = Date.now();
  const reg = await (await request.post(`${API}/api/auth/register`, { data: { organization_name: `Phone Shop ${id}`, name: "Owner",
    email: `phone-${id}@example.com`, password: "Sup3r-secret-pass!" } })).json();
  const auth = { Authorization: `Bearer ${reg.access_token}` };
  const site = (await (await request.get(`${API}/api/sites`, { headers: auth })).json()).sites[0];
  const { code } = await (await request.post(`${API}/api/sites/${site.id}/pairing-code`, { headers: auth, data: {} })).json();
  const paired = await (await request.post(`${API}/api/edge/pair`, { data: { code, agent_name: "Shop PC" } })).json();
  const cam = await (await request.post(`${API}/api/cameras`, { headers: auth, data: { name: "A very long camera name at the back storeroom door",
    site_id: site.id, rtsp_url: "rtsp://192.0.2.60:554/cam", seed_retail_zones: false } })).json();
  for (const [type, severity] of [["intrusion", "high"], ["loitering", "medium"], ["after_hours_motion", "high"]]) {
    expect((await request.post(`${API}/api/edge/events`, { headers: { "X-API-Key": paired.api_key }, data: {
      camera_id: cam.id, type, severity, source_uid: randomUUID(), occurred_at: new Date(Date.now() - 120_000).toISOString() } })).status()).toBe(201);
  }
  await page.goto("/login");
  await page.evaluate((t) => { localStorage.setItem("ct_access_token", t); localStorage.setItem("ct_lang", "en"); }, reg.access_token);

  const problems = [];
  const small44 = new Map();
  for (const size of SIZES) {
    await page.setViewportSize({ width: size.width, height: size.height });
    for (const path of PAGES) {
      await page.goto(path);
      await expect(page.locator("main h1").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      const r = await page.evaluate(() => {
        const vw = window.innerWidth;
        const overflow = document.scrollingElement.scrollWidth - vw;
        const sel = "button, a.btn, [role=button], select, input:not([type=hidden]), nav a";
        const tooSmall = [], under44 = [];
        for (const el of document.querySelectorAll(sel)) {
          const b = el.getBoundingClientRect();
          if (!b.width || !b.height || getComputedStyle(el).visibility === "hidden") continue;
          // 2.5.8 counts the target or the label that wraps a checkbox; a wrapping label of 24 px passes.
          const box = el.closest("label")?.getBoundingClientRect() || b;
          const name = (el.getAttribute("aria-label") || el.innerText || el.id || el.type || el.tagName).trim().slice(0, 40);
          if (box.width < 24 || box.height < 24) tooSmall.push(`${name} ${Math.round(box.width)}x${Math.round(box.height)}`);
          else if (box.height < 44) under44.push(name);
        }
        const bottomNav = [...document.querySelectorAll("nav[aria-label]")].some((n) => getComputedStyle(n).position === "fixed"
          && n.getBoundingClientRect().bottom >= window.innerHeight - 1 && n.getBoundingClientRect().height > 0
          && getComputedStyle(n).display !== "none");  // offsetParent is always null for fixed elements
        // Name what sticks out: the outermost elements whose right edge passes the screen edge.
        const wide = [];
        if (overflow > 1) {
          for (const el of document.querySelectorAll("body *")) {
            const b = el.getBoundingClientRect();
            if (b.right <= vw + 1 || !b.width) continue;
            if (el.parentElement && el.parentElement.getBoundingClientRect().right > vw + 1) continue;
            let p = el.parentElement, clipped = false;  // inside a scroll box that clips it? then it is not the page
            while (p && p !== document.body) { if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowX)) { clipped = true; break; } p = p.parentElement; }
            if (!clipped) wide.push(`${el.tagName.toLowerCase()}${el.dataset.testid ? `[${el.dataset.testid}]` : ""}.${[...el.classList].slice(0, 3).join(".")} "${(el.innerText || "").trim().slice(0, 30)}" right=${Math.round(b.right)}`);
          }
        }
        return { overflow, tooSmall, under44, bottomNav, wide: wide.slice(0, 4) };
      });
      if (r.overflow > 1) problems.push(`${size.name} ${path}: scrolls sideways by ${r.overflow}px (${r.wide.join("; ")})`);
      if (r.tooSmall.length) problems.push(`${size.name} ${path}: targets under 24px: ${r.tooSmall.join(", ")}`);
      if (size.width < 1024 && !r.bottomNav) problems.push(`${size.name} ${path}: no bottom bar`);
      small44.set(path, Math.max(small44.get(path) || 0, r.under44.length));
      if (size.width === 390) {
        await page.screenshot({ path: test.info().outputPath(`390${path === "/" ? "-today" : path.replace(/\//g, "-")}.png`), fullPage: true });
        await settle(page);
        const scan = await new AxeBuilder({ page }).analyze();
        for (const v of scan.violations.filter((x) => ["serious", "critical"].includes(x.impact))) {
          problems.push(`${size.name} ${path}: axe ${v.id} (${v.nodes.length})`);
        }
      }
    }
  }
  console.log(`MEASURED controls 24-43 px tall (pass 2.5.8, below the 44 px comfort size), worst size per page: ${JSON.stringify(Object.fromEntries(small44))}`);
  expect(problems).toEqual([]);

  // Installable: manifest fields and icons that are real PNGs of the stated size.
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  expect(manifest).toMatchObject({ name: "CamTrack", display: "standalone", start_url: "/" });
  expect(manifest.description).not.toMatch(/whatsapp|leakage/i); // only what CamTrack really does
  for (const icon of manifest.icons) {
    const res = await request.get(icon.src);
    expect(res.headers()["content-type"]).toContain("image/png");
    const [w, h] = pngSize(await res.body());
    expect(`${w}x${h}`).toBe(icon.sizes);
  }
  expect(manifest.icons.some((i) => i.purpose === "maskable")).toBe(true);
  const sw = await page.evaluate(async () => {
    const reg = await Promise.race([navigator.serviceWorker.ready, new Promise((r) => setTimeout(() => r(null), 10_000))]);
    return reg?.active?.scriptURL || null;
  });
  expect(sw).toMatch(/\/sw\.js$/);

  // Offline: a plain notice instead of pages that silently stop updating.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);
  await context.setOffline(true);
  await expect(page.getByTestId("offline-banner")).toContainText("No internet connection on this phone.");
  await context.setOffline(false);
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);

  // Data saver is remembered on this phone.
  await page.goto("/live");
  const saver = page.getByLabel(/Save mobile data/);
  await expect(saver).not.toBeChecked();
  await saver.check();
  await page.reload();
  await expect(page.getByLabel(/Save mobile data/)).toBeChecked();
  console.log(`phone layouts checked: ${SIZES.length} sizes x ${PAGES.length} pages`);
});
