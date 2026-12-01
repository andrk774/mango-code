import { chromium } from "@playwright/test";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";

// Requires running API, Gitea, PostgreSQL and a worker with its sandbox image.
const fixture = JSON.parse(
  await readFile(
    new URL("../../.runtime/integration.json", import.meta.url),
    "utf8",
  ),
);
const browser = await chromium.launch({ channel: "msedge", headless: true });
await mkdir("test-results", { recursive: true });
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(process.env.MANGO_UI_URL || "http://127.0.0.1:5178");
  await page.getByLabel("Персональный токен Gitea").fill(fixture.owner.token);
  await page.getByRole("button", { name: "Войти в пространство" }).click();
  await page
    .getByRole("heading", { name: fixture.repo, exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Создать задачу" }).click();
  await page.getByLabel("Ветка").selectOption("main");
  await page.getByLabel("Что нужно сделать?").selectOption("ci");
  await page
    .getByLabel("Команда проверки, JSON-массив аргументов")
    .fill('["python", "app.py"]');
  await page
    .getByLabel("Описание задачи")
    .fill("Browser integration: execute app.py on source SHA");
  await page.getByLabel("Файлы для контекста", { exact: false }).fill("app.py");
  await page.getByLabel("Предельная стоимость, USD").fill("0.1");
  const createdResponse = page.waitForResponse(
    (r) => r.url().endsWith("/api/tasks") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Поставить в очередь" }).click();
  const created = await createdResponse;
  assert.equal(created.status(), 201);
  const task = await created.json();
  const terminal = await page.waitForResponse(
    async (r) => {
      if (
        !r.url().endsWith("/api/tasks/" + task.id) ||
        r.request().method() !== "GET" ||
        !r.ok()
      )
        return false;
      return ["succeeded", "failed", "timed_out", "cancelled"].includes(
        (await r.json()).state,
      );
    },
    { timeout: 180000 },
  );
  const result = await terminal.json();
  assert.equal(
    result.state,
    "succeeded",
    result.error || "CI task did not succeed",
  );
  assert.equal(result.result?.ci?.passed, true);
  assert.equal(result.result?.checked_sha, result.source_sha);
  await page.getByText("CI passed", { exact: true }).waitFor();
  await page
    .getByText("Результат CI на указанном SHA", { exact: true })
    .waitFor();
  assert.deepEqual(errors, []);
  await page.screenshot({ path: "test-results/real-ci.png", fullPage: true });
  await writeFile(
    "test-results/real-ci-report.json",
    JSON.stringify(
      {
        status: "passed",
        task_id: task.id,
        source_sha: result.source_sha,
        checked_sha: result.result.checked_sha,
        checks: [
          "browser login",
          "CI argv submission",
          "worker execution",
          "CI result rendered",
          "exact SHA",
          "no page errors",
        ],
      },
      null,
      2,
    ),
  );
  console.log(
    "PASS real browser CI: submitted argv, worker succeeded, exact SHA verified, result displayed",
  );
  await context.close();
} finally {
  await browser.close();
}
