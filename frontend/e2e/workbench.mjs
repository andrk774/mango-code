// Real local Gitea/API acceptance. Uses only the disposable integration repository.
// No AI task is submitted and no provider API is called.
import { chromium } from "@playwright/test";
import { readFile, mkdir } from "node:fs/promises";
import assert from "node:assert/strict";
const fixture = JSON.parse(
  await readFile(
    new URL("../../.runtime/integration.json", import.meta.url),
    "utf8",
  ),
);
const out = process.env.MANGO_SCREENSHOT_DIR || "test-results/workbench";
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "msedge",
  headless: true,
});
const base = process.env.MANGO_UI_URL || "http://localhost:8088";
const gitBase = process.env.GITEA_TEST_URL || "http://127.0.0.1:3300/api/v1";
const fixtureBranch = "ui-workbench-" + Date.now();
let fixturePull;
async function git(path, method = "GET", body) {
  const r = await fetch(gitBase + "/repos/" + fixture.repo + path, {
    method,
    headers: {
      Authorization: "token " + fixture.owner.token,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw Error("Fixture API " + method + " failed: " + r.status);
  return r.status === 204 ? null : await r.json();
}
try {
  await git("/branches", "POST", {
    new_branch_name: fixtureBranch,
    old_branch_name: "main",
  });
  await git("/contents/" + fixtureBranch + ".txt", "POST", {
    branch: fixtureBranch,
    message: "UI acceptance fixture",
    content: Buffer.from("Local UI acceptance fixture\n").toString("base64"),
  });
  fixturePull = await git("/pulls", "POST", {
    head: fixtureBranch,
    base: "main",
    title: "Mango workspace · проверка интерфейса",
    body: "Локальный тестовый PR для проверки отображения diff и ревью. Создан автоматизированным сценарием приёмки, без запросов к AI.",
  });
  for (const width of [1440, 768, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 1000 } });
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    async function shot(name) {
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        name + " overflow " + width,
      );
      await page.screenshot({
        path: `${out}/${name}-${width}.png`,
        fullPage: true,
      });
    }
    await page.goto(base);
    await page.getByRole("heading", { name: "Вход в Mango Code" }).waitFor();
    await shot("landing");
    await page.getByRole("tab", { name: "Безопасность", exact: true }).click();
    await page
      .getByRole("heading", { name: "Находки, которые можно проверить." })
      .waitFor();
    await page.getByLabel("Персональный токен Gitea").fill(fixture.owner.token);
    await page.getByRole("button", { name: "Войти в пространство" }).click();
    await page
      .getByRole("heading", { name: fixture.repo, exact: true })
      .waitFor();
    await shot("projects");
    const nav = (name) =>
      page
        .getByRole("navigation", { name: "Основная навигация" })
        .getByRole("button", { name, exact: true })
        .click();
    await nav("Планирование");
    await page
      .getByLabel("Репозиторий для планирования")
      .selectOption(fixture.repo);
    await page.getByRole("button", { name: "Новая issue +" }).click();
    const title = `UI acceptance ${width} / ${Date.now()}`;
    await page.getByLabel("Название issue").fill(title);
    await page
      .getByLabel("Описание issue")
      .fill(
        "Проверить переход: issue → план → AI-сессия → ревью → проверки. Локальный приёмочный сценарий; запрос к AI не запускается.",
      );
    await page
      .getByRole("button", { name: "Создать issue", exact: true })
      .click();
    await page.getByRole("heading", { name: title, exact: true }).waitFor();
    await shot("planning");
    await page
      .getByRole("button", { name: "Закрыть issue", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Открыть заново", exact: true })
      .waitFor();
    await page.getByRole("button", { name: "Составить план с AI" }).click();
    await page
      .getByRole("heading", { name: "Новая задача", exact: true })
      .waitFor();
    assert.ok(
      (await page.getByLabel("Описание задачи", {exact: true}).inputValue()).includes(title),
    );
    await nav("ИИ-задачи");
    await page.getByRole("heading", { name: "AI-сессии" }).waitFor();
    await shot("sessions");
    if (await page.locator(".task-row").count()) {
      await page.locator(".task-row").first().click();
      await page
        .getByLabel("Продолжение сессии")
        .fill("Черновик сохраняется при переключении разделов");
      await nav("Проекты");
      await nav("ИИ-задачи");
      assert.equal(
        await page.getByLabel("Продолжение сессии").inputValue(),
        "Черновик сохраняется при переключении разделов",
      );
      await shot("session-detail");
      await page
        .getByRole("button", { name: "Все задачи", exact: true })
        .click();
    }
    await page
      .getByRole("button", { name: /Составить план.*Выберите код/ })
      .click();
    await page
      .getByRole("heading", { name: "Новая задача", exact: true })
      .waitFor();
    assert.ok(
      (await page.getByLabel("Описание задачи", {exact: true}).inputValue()).includes(
        "пошаговый план",
      ),
    );
    await shot("task-form");
    await nav("Pull requests");
    await page.getByLabel("Репозиторий для ревью").selectOption(fixture.repo);
    await page
      .locator(".pull-row")
      .filter({ hasText: fixturePull.title })
      .click();
    await page.locator(".review-title").waitFor();
    await shot("review");
    await page.getByRole("button", { name: /Изменения/ }).click();
    await page.locator(".diff-view").waitFor();
    await shot("diff");
    await nav("Проверки");
    await page
      .getByRole("heading", { name: "Проверки", exact: true })
      .waitFor();
    await shot("checks");
    await nav("Безопасность");
    await page
      .getByLabel("Репозиторий для проверки")
      .selectOption(fixture.repo);
    const scan = page.getByRole("button", {
      name: "Проверить код ↗",
      exact: true,
    });
    const scanResponse = page.waitForResponse(
      (r) =>
        r.url().includes("/workbench/repos/") &&
        r.url().endsWith("/security") &&
        r.request().method() === "POST",
    );
    await scan.click();
    assert.equal((await scanResponse).status(), 201);
    await page.waitForFunction(() =>
      [...document.querySelectorAll("button")].some(
        (b) => b.textContent === "Проверить код ↗" && !b.disabled,
      ),
    );
    await page
      .getByText(/Совпадений по этим правилам нет|Находки/)
      .first()
      .waitFor({ timeout: 90000 });
    await shot("security");
    assert.deepEqual(errors, []);
    console.log(
      `PASS ${width}: landing, issue create/close, plan prefill, sessions, PR/diff, checks, real source scan; no overflow or JS errors`,
    );
    await page.close();
  }
} finally {
  await browser.close();
  if (fixturePull)
    await git("/pulls/" + fixturePull.number, "PATCH", { state: "closed" });
  await git("/branches/" + fixtureBranch, "DELETE");
}
