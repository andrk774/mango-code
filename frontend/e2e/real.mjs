import { chromium } from "@playwright/test";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";

// Dedicated fixtures created by scripts/integration_seed.py; never log secrets.
const fixture = JSON.parse(
  await readFile(
    new URL("../../.runtime/integration.json", import.meta.url),
    "utf8",
  ),
);
const browser = await chromium.launch({ channel: "msedge", headless: true });
const report = [];
await mkdir("test-results", { recursive: true });
try {
  for (const viewport of [
    { width: 1440, height: 1000 },
    { width: 390, height: 844 },
  ]) {
    const context = await browser.newContext({ viewport });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(process.env.MANGO_UI_URL || "http://127.0.0.1:5178");
    await page.getByRole("heading", { name: "Вход в Mango Code" }).waitFor();
    await page.getByLabel("Персональный токен Gitea").fill(fixture.owner.token);
    await page.getByRole("button", { name: "Войти в пространство" }).click();
    await page
      .getByRole("heading", { name: fixture.repo, exact: true })
      .waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.getByRole("button", { name: "Создать задачу" }).click();
    await page.getByLabel("Ветка").selectOption("main");
    if (viewport.width === 390) {
      await page.getByLabel("Что нужно сделать?").selectOption("ci");
      await page
        .getByLabel("Команда проверки, JSON-массив аргументов")
        .fill('["python", "app.py"]');
    }
    await page
      .getByLabel("Описание задачи")
      .fill("Browser integration: explain app.py");
    await page
      .getByLabel("Файлы для контекста", { exact: false })
      .fill("app.py");
    await page.getByLabel("Предельная стоимость, USD").fill("0.01");
    const createdResponse = page.waitForResponse(
      (r) => r.url().endsWith("/api/tasks") && r.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Поставить в очередь" }).click();
    const created = await createdResponse;
    assert.equal(created.status(), 201, "Create task must succeed");
    const task = await created.json();
    await page
      .getByRole("button", { name: "Отменить задачу", exact: true })
      .click();
    await page.getByText("Отменена", { exact: true }).waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.equal(
      await page.evaluate(() => localStorage.length + sessionStorage.length),
      0,
    );
    assert.deepEqual(errors, []);
    await page.screenshot({
      path: `test-results/real-task-${viewport.width}.png`,
      fullPage: true,
    });
    const outsider = await browser.newContext();
    const op = await outsider.newPage();
    await op.goto(process.env.MANGO_UI_URL || "http://127.0.0.1:5178");
    await op
      .getByLabel("Персональный токен Gitea")
      .fill(fixture.outsider.token);
    await op.getByRole("button", { name: "Войти в пространство" }).click();
    await op.getByText("Пока нет доступных проектов").waitFor();
    const denied = await op.evaluate(async (id) => {
      const r = await fetch("/api/tasks/" + id);
      return r.status;
    }, task.id);
    assert.equal(denied, 404, "Other account cannot read task");
    report.push({
      viewport,
      status: "passed",
      checks: [
        "real Gitea token login",
        "allowed repository",
        "database task creation",
        "task cancellation",
        "outsider task denied",
        "responsive layout",
        "no browser token storage",
        "no page errors",
      ],
    });
    await outsider.close();
    await context.close();
    console.log(
      `PASS real integration ${viewport.width}: login, repo, create, cancel, outsider denied, responsive`,
    );
  }
  await writeFile(
    "test-results/real-report.json",
    JSON.stringify(report, null, 2),
  );
} finally {
  await browser.close();
}
