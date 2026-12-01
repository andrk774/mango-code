import { chromium } from "@playwright/test";
import { readFile, mkdir } from "node:fs/promises";
import { randomBytes } from "node:crypto";
import assert from "node:assert/strict";

const admin = JSON.parse(
  await readFile(
    new URL("../../.runtime/admin-integration.json", import.meta.url),
    "utf8",
  ),
);
const fixture = JSON.parse(
  await readFile(
    new URL("../../.runtime/integration.json", import.meta.url),
    "utf8",
  ),
);
const browser = await chromium.launch({ channel: "msedge", headless: true });
await mkdir("test-results", { recursive: true });
const url = process.env.MANGO_UI_URL || "http://localhost:8088";
async function signin(page, token) {
  await page.goto(url);
  await page.getByLabel("Персональный токен Gitea").fill(token);
  await page.getByRole("button", { name: "Войти в пространство" }).click();
  await page
    .getByRole("button", { name: "Пользователи", exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Пользователи", exact: true }).click();
}
try {
  for (const width of [1440, 390]) {
    const context = await browser.newContext({
      viewport: { width, height: 1000 },
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await signin(page, admin.token);
    await page.getByRole("button", { name: "Добавить пользователя" }).click();
    const name = "test-ui-" + randomBytes(4).toString("hex");
    await page.getByLabel("Логин", { exact: true }).fill(name);
    await page.getByLabel("Имя", { exact: true }).fill("Тестовый участник");
    await page
      .getByLabel("Email", { exact: true })
      .fill(name + "@example.invalid");
    await page
      .getByLabel("Временный пароль", { exact: false })
      .fill(randomBytes(24).toString("hex"));
    await page
      .getByRole("button", { name: "Создать пользователя", exact: true })
      .click();
    await page
      .getByRole("status")
      .filter({ hasText: "Пользователь создан" })
      .waitFor();
    await page.getByLabel("Поиск пользователей на странице").fill(name);
    const row = page.locator(".people-table tr").filter({ hasText: name });
    await row.getByRole("button", { name: "Изменить", exact: true }).click();
    await page
      .getByLabel("Роль платформы", { exact: true })
      .selectOption("admin");
    assert.equal(
      await page
        .getByRole("button", { name: "Сохранить пользователя" })
        .isEnabled(),
      false,
    );
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Сохранить пользователя" }).click();
    await page
      .getByRole("status")
      .filter({ hasText: "Права сохранены" })
      .waitFor();
    assert.ok((await row.textContent()).includes("Администратор"));
    await row.getByRole("button", { name: "Изменить", exact: true }).click();
    await page
      .getByLabel("Роль платформы", { exact: true })
      .selectOption("member");
    await page.getByLabel("Статус аккаунта").selectOption("blocked");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Сохранить пользователя" }).click();
    await page
      .getByRole("status")
      .filter({ hasText: "Права сохранены" })
      .waitFor();
    await page.getByText("Заблокирован", { exact: true }).waitFor();
    await page.screenshot({
      path: `test-results/users-${width}.png`,
      fullPage: true,
    });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await context.close();

    const ownerContext = await browser.newContext({
      viewport: { width, height: 1000 },
    });
    const owner = await ownerContext.newPage();
    owner.on("pageerror", (e) => errors.push(e.message));
    await signin(owner, fixture.owner.token);
    assert.equal(
      await owner
        .getByRole("button", { name: "Учётные записи", exact: true })
        .count(),
      0,
    );
    await owner
      .getByLabel("Проект для управления доступом")
      .selectOption(fixture.repo);
    await owner
      .getByLabel("Логин участника", { exact: true })
      .fill(fixture.outsider.login);
    await owner
      .getByLabel("Роль в проекте", { exact: true })
      .selectOption("read");
    await owner.getByRole("button", { name: "Сохранить доступ" }).click();
    await owner.getByRole("status").filter({ hasText: "Доступ @" }).waitFor();
    const member = owner
      .locator(".people-table tr")
      .filter({ hasText: fixture.outsider.login });
    await member.getByRole("button", { name: "Изменить роль" }).click();
    await owner
      .getByLabel("Роль в проекте", { exact: true })
      .selectOption("write");
    await owner.getByRole("button", { name: "Сохранить доступ" }).click();
    await owner
      .getByRole("status")
      .filter({ hasText: "Разработчик" })
      .waitFor();
    await owner.screenshot({
      path: `test-results/members-${width}.png`,
      fullPage: true,
    });
    await member.getByRole("button", { name: "Удалить", exact: true }).click();
    await owner
      .getByRole("button", { name: "Удалить доступ", exact: true })
      .click();
    await owner
      .getByRole("status")
      .filter({ hasText: "Прямой доступ" })
      .waitFor();
    assert.ok(
      await owner.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    await ownerContext.close();
    console.log(
      `PASS users ${width}: create, promote, block, confirmation, grant/change/revoke project role, no JS errors`,
    );
  }
} finally {
  await browser.close();
}
