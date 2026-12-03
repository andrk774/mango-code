// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { CheckResult, Session, SecurityCenter, DiffView } from "./Workbench";
import { linkedPulls, PullReview, type Pull } from "./Reviews";
import type { Task } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const response = (value: unknown, status = 200) =>
  Promise.resolve(
    new Response(JSON.stringify(value), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
const task: Task = {
  id: "one",
  repo: "team/repo",
  branch: "main",
  source_sha: "a".repeat(40),
  kind: "question",
  state: "succeeded",
  created_at: "2026-12-03T10:00:00Z",
  prompt: "Explain",
  files: ["app.py"],
  result: { text: "An answer" },
};
const repo = {
  id: 1,
  full_name: "team/repo",
  default_branch: "main",
  html_url: "https://git.example/team/repo",
  permissions: { push: true },
};
const pull: Pull = {
  number: 1,
  title: "Change",
  state: "open",
  body: "Description",
  html_url: repo.html_url + "/pulls/1",
  head: { ref: "feature", sha: "a".repeat(40), repo: { id: 1 } },
  base: { ref: "main", repo: { id: 1 } },
};

it("never treats successful AI execution without CI as a passing check", () => {
  render(<CheckResult task={task} />);
  expect(screen.getByText("Проверка не запускалась")).toBeTruthy();
  expect(screen.queryByText("Проверка пройдена")).toBeNull();
});

it("does not label a running AI question as a running CI check", () => {
  render(<CheckResult task={{...task,state:'running'}}/>);
  expect(screen.getByText('Проверка не запускалась')).toBeTruthy();
  expect(screen.queryByText('Проверка выполняется')).toBeNull();
});

it("preserves a draft on panel remount and submits an authorized parent reference", async () => {
  const drafts = new Map<string, string>();
  const created = vi.fn();
  let body: unknown;
  vi.stubGlobal(
    "fetch",
    vi.fn((url, options) => {
      if (options?.method === "POST") {
        body = JSON.parse(options.body);
        return response({ ...task, id: "two", state: "queued" });
      }
      return response({ tasks: [task], truncated: false });
    }),
  );
  const props = {
    task,
    userId: 1,
    settings: { model: "test", max_budget: 1 },
    onOpen: vi.fn(),
    onCreated: created,
    onCancel: vi.fn(),
    back: vi.fn(),
    drafts,
  };
  const first = render(<Session {...props} />);
  fireEvent.change(screen.getByLabelText("Продолжение сессии"), {
    target: { value: "Keep my draft" },
  });
  first.unmount();
  render(<Session {...props} />);
  expect(
    (screen.getByLabelText("Продолжение сессии") as HTMLTextAreaElement).value,
  ).toBe("Keep my draft");
  fireEvent.click(screen.getByRole("button", { name: "Продолжить ↑" }));
  await waitFor(() => expect(created).toHaveBeenCalledOnce());
  expect(body).toMatchObject({
    parent_task_id: "one",
    repo: "team/repo",
    branch: "main",
    files: ["app.py"],
    prompt: "Keep my draft",
  });
  expect(drafts.size).toBe(0);
});

it("does not call a matching fork branch a stacked PR", () => {
  const child = {
    ...pull,
    number: 2,
    head: { ref: "child", sha: "b".repeat(40), repo: { id: 1 } },
    base: { ref: "feature", repo: { id: 1 } },
  };
  expect(linkedPulls(pull, [pull, child])).toEqual([child]);
  expect(
    linkedPulls(pull, [
      { ...child, base: { ref: "feature", repo: { id: 9 } } },
    ]),
  ).toEqual([]);
});

it("ignores a late follow-up response after the session has unmounted", async () => {
  let resolve!: (value: Response) => void;
  const created = vi.fn();
  const drafts = new Map<string, string>();
  vi.stubGlobal(
    "fetch",
    vi.fn((_url, options) =>
      options?.method === "POST"
        ? new Promise<Response>((r) => {
            resolve = r;
          })
        : response({ tasks: [task], truncated: false }),
    ),
  );
  const view = render(
    <Session
      task={task}
      userId={1}
      settings={{ max_budget: 1 }}
      onOpen={vi.fn()}
      onCreated={created}
      onCancel={vi.fn()}
      back={vi.fn()}
      drafts={drafts}
    />,
  );
  fireEvent.change(screen.getByLabelText("Продолжение сессии"), {
    target: { value: "Keep pending draft" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Продолжить ↑" }));
  view.unmount();
  resolve(
    new Response(JSON.stringify({ ...task, id: "late" }), {
      status: 201,
      headers: { "Content-Type": "application/json" },
    }),
  );
  await new Promise((r) => setTimeout(r, 0));
  expect(created).not.toHaveBeenCalled();
  expect(drafts.get("1:one")).toBe("Keep pending draft");
});

it("renders diff source as text, including HTML and script-like content", () => {
  render(<DiffView diff={"+<img src=x onerror=alert(1)>\n-previous"} />);
  expect(screen.getByText("+<img src=x onerror=alert(1)>")).toBeTruthy();
  expect(document.querySelector("img")).toBeNull();
});

it("shows missing and incomplete security coverage without a safe badge", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url) =>
      String(url).endsWith("/branches")
        ? response([{ name: "main" }])
        : response({
            current_sha: "a".repeat(40),
            stale: true,
            scan: {
              id: "scan",
              source_sha: "b".repeat(40),
              created_at: task.created_at,
              result: {
                findings: [],
                scanned_files: 1,
                total_files: 2,
                skipped_files: ["large.bin"],
                complete: false,
                limitations: "Bounded signature scan",
              },
            },
          }),
    ),
  );
  render(<SecurityCenter repos={[repo]} />);
  await screen.findByText("Совпадений по этим правилам нет");
  expect(screen.getByText(/Ветка изменилась после проверки/)).toBeTruthy();
  expect(screen.getByText(/Покрытие неполное/)).toBeTruthy();
  expect(screen.queryByText("Безопасно")).toBeNull();
});

it("submits a review with the displayed exact commit and retains text on conflict", async () => {
  let posted: Record<string, unknown> = {};
  vi.stubGlobal(
    "fetch",
    vi.fn((url, options) => {
      if (options?.method === "POST") {
        posted = JSON.parse(options.body);
        return response({ detail: "PR изменился" }, 409);
      }
      if (String(url).includes("/forge/"))
        return response({ pull, diff: "+change", sha: pull.head.sha });
      return response({
        sha: pull.head.sha,
        reviews: [],
        comments: [],
        checks: { statuses: [] },
        truncated: false,
      });
    }),
  );
  render(<PullReview repo={repo} number={1} all={[pull]} onSelect={vi.fn()} />);
  await screen.findByLabelText("Текст ревью");
  fireEvent.change(screen.getByLabelText("Текст ревью"), {
    target: { value: "Please add tests" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Отправить ревью" }));
  await screen.findByRole("alert");
  expect(posted).toEqual({
    expected_sha: pull.head.sha,
    event: "COMMENT",
    body: "Please add tests",
  });
  expect(
    (screen.getByLabelText("Текст ревью") as HTMLTextAreaElement).value,
  ).toBe("Please add tests");
});
