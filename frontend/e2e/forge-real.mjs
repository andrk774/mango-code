import { chromium } from "@playwright/test";
import { readFile, mkdir } from "node:fs/promises";
import assert from "node:assert/strict";
const fixture = JSON.parse(
  await readFile(
    new URL("../../.runtime/integration.json", import.meta.url),
    "utf8",
  ),
);
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 1000 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("http://127.0.0.1:5178");
    await page.locator("#token").fill(fixture.owner.token);
    await page.locator("form button.primary").first().click();
    await page
      .getByRole("heading", { name: fixture.repo, exact: true })
      .waitFor();
    const card = page
      .locator(".repo-card")
      .filter({
        has: page.getByRole("heading", { name: fixture.repo, exact: true }),
      });
    await card.getByRole("button", { name: /PR/ }).click();
    await page.getByRole("button", { name: "app.py", exact: true }).click();
    await page
      .locator(".forge-source h2")
      .filter({ hasText: "app.py" })
      .waitFor();
    assert.ok(await page.locator(".forge-source pre").innerText());
    await page
      .getByRole("button", { name: "Pull requests", exact: true })
      .click();
    await page.waitForTimeout(400);
    assert.equal(errors.length, 0);
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await mkdir("test-results", { recursive: true });
    await page.screenshot({
      path: `test-results/forge-${width}.png`,
      fullPage: true,
    });
    await page.close();
  }
  console.log("Forge desktop and mobile browser checks passed");
} finally {
  await browser.close();
}
