import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

// Browser behavior fixtures only. This is not a Gitea / PostgreSQL integration test.
const browser = await chromium.launch({ channel: "msedge", headless: true });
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
    let authenticated = false;
    let submitted;
    let state = "queued";
    const task = () => ({
      id: "test-task",
      repo: "team/project",
      branch: "main",
      kind: "question",
      source_sha: "a".repeat(40),
      state,
      progress: 0,
      logs: [],
      created_at: "2026-12-01T10:00:00Z",
    });
    await page.route("**/api/**", async (route) => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      let status = 200;
      let body;
      if (path === "/api/session") {
        if (req.method() === "POST") {
          assert.equal(req.headers()["x-mango-request"], "1");
          authenticated = true;
        }
        if (req.method() === "DELETE") authenticated = false;
        status = authenticated ? 200 : 401;
        body = authenticated
          ? { id: 1, login: "tester" }
          : { detail: "Требуется вход" };
      } else if (!authenticated) {
        status = 401;
        body = { detail: "Требуется вход" };
      } else if (path === "/api/repos")
        body = [
          {
            id: 1,
            full_name: "team/project",
            default_branch: "main",
            description: "Тестовый репозиторий для проверки интерфейса",
            html_url: "http://localhost:3000/team/project",
            permissions: { push: true },
          },
        ];
      else if (path === "/api/repos/team/project/branches")
        body = [{ name: "main", commit: { id: "a".repeat(40) } }];
      else if (path === "/api/settings")
        body = {
          model: "fixture-model",
          endpoint: "https://provider.example/v1",
          provider_configured: false,
          worker_available: false,
          max_budget: 1,
        };
      else if (path === "/api/tasks" && req.method() === "POST") {
        submitted = req.postDataJSON();
        body = task();
      } else if (path === "/api/tasks") body = submitted ? [task()] : [];
      else if (path === "/api/tasks/test-task/cancel") {
        state = "cancelled";
        body = task();
      } else if (path === "/api/tasks/test-task") body = task();
      else if (path === "/api/audit") body = [];
      else {
        status = 404;
        body = { detail: "Не найдено" };
      }
      await route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(body),
      });
    });
    await page.goto(process.env.MANGO_UI_URL || "http://127.0.0.1:5178");
    await page.getByRole("heading", { name: "Вход в Mango Code" }).waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "Login horizontal overflow",
    );
    await page.getByLabel("Персональный токен Gitea").fill("test-only-fixture");
    await page.getByRole("button", { name: "Войти в пространство" }).click();
    await page.getByRole("heading", { name: "team/project" }).waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "Projects horizontal overflow",
    );
    await page.screenshot({
      path: `test-results/projects-${viewport.width}.png`,
      fullPage: true,
    });
    await page.getByRole("button", { name: "Создать задачу" }).click();
    await page.getByLabel("Ветка").selectOption("main");
    await page.getByLabel("Описание задачи").fill("Объясни проверку прав");
    await page
      .getByLabel("Файлы для контекста", { exact: false })
      .fill("src/auth.py");
    await page.getByRole("button", { name: "Поставить в очередь" }).click();
    await page
      .getByRole("button", { name: "Отменить задачу", exact: true })
      .waitFor();
    assert.equal(submitted.repo, "team/project");
    assert.deepEqual(submitted.files, ["src/auth.py"]);
    await page
      .getByRole("button", { name: "Отменить задачу", exact: true })
      .click();
    await page.getByText("Отменена", { exact: true }).waitFor();
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "Task horizontal overflow",
    );
    assert.equal(
      await page.evaluate(() => localStorage.length + sessionStorage.length),
      0,
    );
    assert.deepEqual(errors, []);
    await context.close();
    console.log(
      `PASS browser ${viewport.width}: login, projects, create task, cancel, no overflow, no browser token storage`,
    );
  }
} finally {
  await browser.close();
}
