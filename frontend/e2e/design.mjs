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
await mkdir("test-results", { recursive: true });
try {
  for (const width of [1440, 768, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 1000 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(process.env.MANGO_UI_URL || "http://localhost:8088");
    await page.getByRole("heading", { name: "Вход в Mango Code" }).waitFor();
    await page.screenshot({
      path: `test-results/design-login-${width}.png`,
      fullPage: true,
    });
    await page.getByLabel("Персональный токен Gitea").fill(fixture.owner.token);
    await page.getByRole("button", { name: "Войти в пространство" }).click();
    await page
      .getByRole("heading", { name: fixture.repo, exact: true })
      .waitFor();
    await page.screenshot({
      path: `test-results/design-projects-${width}.png`,
      fullPage: true,
    });
    const search = page.getByLabel("Поиск проектов");
    await search.fill("no-such-project-xyz");
    await page.getByRole("heading", { name: "Ничего не найдено" }).waitFor();
    await page.getByRole("button", { name: "Сбросить поиск" }).click();
    assert.equal(await search.inputValue(), "");
    await page.getByRole("button", { name: /ИИ-задачи/ }).click();
    const filter = page.getByRole("button", { name: /^Завершённые/ });
    await filter.click();
    assert.equal(await filter.getAttribute("aria-pressed"), "true");
    for (const state of await page
      .locator(".task-row .badge")
      .allTextContents())
      assert.equal(state, "Завершена");
    await page.screenshot({
      path: `test-results/design-tasks-${width}.png`,
      fullPage: true,
    });
    await page
      .getByRole("button", { name: "Новая задача", exact: true })
      .click();
    await page.getByLabel("Репозиторий", { exact: true }).waitFor();
    await page.screenshot({
      path: `test-results/design-form-${width}.png`,
      fullPage: true,
    });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    await page.close();
    console.log(
      `PASS design ${width}: search/reset, task filter, form, responsive, no JS errors`,
    );
  }
} finally {
  await browser.close();
}
