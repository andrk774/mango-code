// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { App } from "./App";
import { safeLink } from "./api";
const user = { id: 1, login: "anna" };
const repo = {
  id: 1,
  full_name: "team/project",
  default_branch: "main",
  html_url: "http://localhost:3000/team/project",
  permissions: { push: true },
};
let signedIn = false;
let taskBody: unknown;
let denyTask = false;
let repositoryRows = [repo];
const request = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const path = String(input);
  let body: unknown;
  let status = 200;
  if (path === "/api/session") {
    if (init?.method === "POST") {
      signedIn = true;
      body = user;
    } else if (init?.method === "DELETE") {
      signedIn = false;
      body = {};
    } else {
      status = signedIn ? 200 : 401;
      body = signedIn ? user : { detail: "Войдите в аккаунт" };
    }
  } else if (path === "/api/repos") body = repositoryRows;
  else if (path === "/api/repos/team/project/branches")
    body = [{ name: "main", commit: { id: "abc123" } }];
  else if (path === "/api/tasks" && init?.method === "POST") {
    taskBody = JSON.parse(String(init.body));
    body = {
      id: "new",
      repo: repo.full_name,
      kind: "question",
      state: "queued",
      source_sha: "abc123",
      created_at: "2026-12-01T10:00:00Z",
    };
  } else if (path === "/api/tasks")
    body = [
      {
        id: "one",
        repo: repo.full_name,
        kind: "question",
        state: "succeeded",
        source_sha: "abc123",
        created_at: "2026-12-01T10:00:00Z",
        result: { ci: { exit_code: 1, log: "test failed" } },
      },
    ];
  else if (path.endsWith('/thread')) body = {tasks: [], truncated: false};
  else if (path === "/api/tasks/one") {
    status = denyTask ? 403 : 200;
    body = denyTask
      ? { detail: "Доступ отозван" }
      : {
          id: "one",
          repo: repo.full_name,
          kind: "question",
          state: "succeeded",
          source_sha: "abc123",
          created_at: "2026-12-01T10:00:00Z",
          result: { answer: "Ответ по src/auth.py" },
        };
  } else if (path === "/api/settings")
    body = {
      model: "test-model",
      endpoint: "https://provider.example/v1",
      provider_configured: false,
      worker_available: false,
      max_budget: 2,
    };
  else if (path === "/api/audit") body = [];
  else throw new Error(`Unhandled request ${path}`);
  return { ok: status < 400, status, json: async () => body } as Response;
});
beforeEach(() => {
  signedIn = false;
  denyTask = false;
  repositoryRows = [repo];
  taskBody = undefined;
  request.mockClear();
  vi.stubGlobal("fetch", request);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("Mango Code interface", () => {
  it("ignores an earlier account's pending response after logout and login", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    let release!: (response: Response) => void;
    request.mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Обновить" }));
    fireEvent.click(
      screen.getAllByRole("button", { name: "Выйти" })[0],
    );
    await screen.findByRole("heading", { name: "Вход в Mango Code" });
    repositoryRows = [];
    fireEvent.change(screen.getByLabelText("Персональный токен Gitea"), {
      target: { value: "another-user-token" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Войти в пространство" }),
    );
    await screen.findByText("Пока нет доступных проектов");
    await act(async () => {
      release({ ok: true, status: 200, json: async () => [repo] } as Response);
    });
    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "team/project" }),
      ).toBeNull(),
    );
  });
  it("signs in without persisting a personal token in browser storage", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "Вход в Mango Code" });
    fireEvent.change(screen.getByLabelText("Персональный токен Gitea"), {
      target: { value: "test-secret" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Войти в пространство" }),
    );
    await screen.findByRole("heading", { name: "team/project" });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(screen.queryByDisplayValue("test-secret")).toBeNull();
    const call = request.mock.calls.find(
      ([p, i]) => p === "/api/session" && i?.method === "POST",
    );
    expect(call?.[1]?.headers).toMatchObject({ "X-Mango-Request": "1" });
  });
  it("creates an actual API task with selected repository, branch, context and budget", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "Создать задачу" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Ветка") as HTMLSelectElement).value).toBe(
        "main",
      ),
    );
    fireEvent.change(screen.getByLabelText("Описание задачи"), {
      target: { value: "Как устроена авторизация?" },
    });
    fireEvent.change(screen.getByLabelText(/Файлы для контекста/), {
      target: { value: "src/auth.py\n src/routes.py " },
    });
    fireEvent.change(screen.getByLabelText("Критерии результата, по одному на строку"), {target:{value:"Ответ ссылается на исходники"}});
    expect(screen.getByText("https://provider.example/v1")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Поставить в очередь" }),
    );
    await screen.findByText("Все задачи");
    expect(taskBody).toEqual({
      acceptance:[{id:"manual-0",type:"manual",text:"Ответ ссылается на исходники"}],
      context_scope: "selected",
      repo: "team/project",
      branch: "main",
      kind: "question",
      prompt: "Как устроена авторизация?",
      workflow: "general",
      project_rules: [],
      files: ["src/auth.py", "src/routes.py"],
      budget: 2,
    });
  });
  it("submits a read-only plan with explicit project rules and resets its mode before a fix", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "Создать задачу" }));
    await waitFor(() => expect((screen.getByLabelText("Ветка") as HTMLSelectElement).value).toBe("main"));
    fireEvent.change(screen.getByLabelText("Описание задачи"), {target: {value: "Подготовь план"}});
    fireEvent.change(screen.getByLabelText(/Файлы для контекста/), {target: {value: "app.py"}});
    fireEvent.change(screen.getByLabelText("Сценарий"), {target: {value: "plan"}});
    fireEvent.change(screen.getByLabelText(/Правила проекта/), {target: {value: "AGENTS.md\n.mango/rules.md"}});
    fireEvent.change(screen.getByLabelText("Что нужно сделать?"), {target: {value: "fix"}});
    expect((screen.getByLabelText("Сценарий") as HTMLSelectElement).value).toBe("general");
    expect(screen.queryByRole("option", {name: "План без изменений"})).toBeNull();
    fireEvent.change(screen.getByLabelText("Что нужно сделать?"), {target: {value: "question"}});
    fireEvent.change(screen.getByLabelText("Сценарий"), {target: {value: "plan"}});
    fireEvent.click(screen.getByRole("button", {name: "Поставить в очередь"}));
    await screen.findByText("Все задачи");
    expect(taskBody).toMatchObject({kind: "question", workflow: "plan", project_rules: ["AGENTS.md", ".mango/rules.md"]});
  });
  it("does not show a denied task result after access is revoked", async () => {
    signedIn = true;
    denyTask = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "ИИ-задачи" }));
    fireEvent.click(
      screen.getByRole("button", { name: /Вопрос по коду.*team\/project/ }),
    );
    await screen.findByRole("alert");
    expect(screen.getByText("Доступ отозван")).toBeTruthy();
    expect(screen.queryByText("Ответ по src/auth.py")).toBeNull();
  });
  it("renders unavailable usage as unknown rather than zero", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "История и расходы" }));
    expect(await screen.findByText("Данные недоступны")).toBeTruthy();
    expect(screen.getByText("Не определена")).toBeTruthy();
  });
  it("rejects script URLs from result links", () => {
    expect(safeLink("javascript:alert(1)")).toBeUndefined();
    expect(safeLink("https://git.example/team/repo")).toBe(
      "https://git.example/team/repo",
    );
  });
  it("validates explicit CI arguments and sends an argv array", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "Создать задачу" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Ветка") as HTMLSelectElement).value).toBe(
        "main",
      ),
    );
    fireEvent.change(screen.getByLabelText("Что нужно сделать?"), {
      target: { value: "ci" },
    });
    fireEvent.change(screen.getByLabelText("Описание задачи"), {
      target: { value: "Run checks" },
    });
    fireEvent.change(screen.getByLabelText(/Файлы для контекста/), {
      target: { value: "app.py" },
    });
    fireEvent.change(
      screen.getByLabelText("Команда проверки, JSON-массив аргументов"),
      { target: { value: "python app.py" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Поставить в очередь" }),
    );
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(taskBody).toBeUndefined();
    fireEvent.change(
      screen.getByLabelText("Команда проверки, JSON-массив аргументов"),
      { target: { value: '["python", "app.py"]' } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Поставить в очередь" }),
    );
    await screen.findByText("Все задачи");
    expect(taskBody).toMatchObject({
      kind: "ci",
      ci_command: ["python", "app.py"],
    });
  });
  it("submits an authorized previous CI task reference for explanation", async () => {
    signedIn = true;
    render(<App />);
    await screen.findByRole("heading", { name: "team/project" });
    fireEvent.click(screen.getByRole("button", { name: "Создать задачу" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Ветка") as HTMLSelectElement).value).toBe(
        "main",
      ),
    );
    fireEvent.change(screen.getByLabelText("Что нужно сделать?"), {
      target: { value: "explain" },
    });
    fireEvent.change(screen.getByLabelText("Ошибка CI и вопрос"), {
      target: { value: "Explain failure" },
    });
    fireEvent.change(screen.getByLabelText(/Файлы для контекста/), {
      target: { value: "app.py" },
    });
    fireEvent.change(screen.getByLabelText("Результат предыдущей проверки"), {
      target: { value: "one" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Поставить в очередь" }),
    );
    await screen.findByText("Все задачи");
    expect(taskBody).toMatchObject({ kind: "explain", ci_task_id: "one" });
  });
});
