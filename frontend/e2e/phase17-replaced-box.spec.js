// The notice that offers to move cameras from a replaced shop PC to the new one. The list of boxes is replaced here (an
// old box counts as silent only after 90 s); tests/test_phase17_replace_box.py covers what the server does.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("owner is offered the move only for a real replacement, and a refusal is shown", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByPlaceholder("Business / Organization Name").fill(`Swap Shop ${stamp}`);
  await page.getByPlaceholder("Your Full Name (Owner)").fill("E2E Owner");
  await page.getByPlaceholder("Email").fill(`swap${stamp}@example.com`);
  await page.getByPlaceholder("Password (min 6 chars)").fill("Sup3r-secret-pass!");
  await page.getByRole("button", { name: "Create Organization" }).click();
  await expect(page).not.toHaveURL(/register/);

  const at = "2026-12-29T17:15:00Z";
  const box = (id, online, camera_count, site_id = 1) => ({ id, online, camera_count, site_id, name: "Shop Edge Box", offline_since: online ? null : at, created_at: at });
  let boxes = [];
  await page.route("**/api/edge-agents", (r) => r.fulfill({ json: { edge_agents: boxes } }));
  await page.route("**/api/sites", (r) => r.fulfill({ json: { sites: [{ id: 1, name: "Main Shop" }, { id: 2, name: "Second" }] } }));
  const notice = page.getByTestId("replaced-box");

  // Not a replacement: an older box covers another PC that is off; a new box in another shop; nothing left to move
  for (const list of [[box(1, true, 2), box(2, false, 3)], [box(1, false, 3), box(2, true, 0, 2)], [box(1, false, 0), box(2, true, 0)]]) {
    boxes = list;
    const seen = page.waitForResponse("**/api/edge-agents");
    await page.goto("/");
    await seen;
    await expect(page.getByTestId("status-line")).toBeVisible();
    await expect(notice).toHaveCount(0);
  }

  boxes = [box(2, true, 0), box(1, false, 3)];
  for (const url of ["/", "/sites"]) {
    await page.goto(url);
    await expect(notice).toContainText("Main Shop");
    await expect(notice).toContainText("3 camera(s)");
  }
  for (const [lang, word] of [["ta", "பெட்டி"], ["hi", "बॉक्स"], ["en", "new box"]]) {
    await page.locator("select").filter({ hasText: "தமிழ்" }).first().selectOption(lang);
    await expect(notice).toContainText(word);
    const axe = await new AxeBuilder({ page }).include("[data-testid=replaced-box]").analyze();
    expect(axe.violations.map((v) => v.id)).toEqual([]);
  }

  const sent = [];
  let refuse = true;
  await page.route("**/api/edge-agents/2/replace", (r) => {
    sent.push(r.request().postDataJSON());
    if (refuse) return r.fulfill({ status: 409, json: { error: "The old box is still connected, so its cameras were not moved.", reason_code: "OLD_BOX_ONLINE" } });
    boxes = [box(2, true, 3)];
    return r.fulfill({ json: { moved: 3 } });
  });
  await notice.getByRole("button").click();
  await expect(notice.getByRole("alert")).toContainText("still connected");
  refuse = false;
  await notice.getByRole("button").click();
  await expect(notice).toHaveCount(0);
  expect(sent).toEqual([{ old_agent_id: 1 }, { old_agent_id: 1 }]);
});
