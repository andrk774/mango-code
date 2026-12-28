import { useEffect, useRef, useState } from "react";
import { api, safeLink } from "./api";
import { Icon } from "./Icon";
import type { Repo, Task, Settings } from "./types";

export const stateLabels: Record<string, string> = {
  queued: "В очереди",
  running: "Выполняется",
  succeeded: "Завершена",
  failed: "Ошибка",
  cancelled: "Остановлена",
  timed_out: "Время истекло",
  success: "Пройдена",
  failure: "Не пройдена",
  pending: "Выполняется",
  error: "Ошибка",
};
export function State({ value }: { value: string }) {
  return (
    <span className={"badge " + value}>{stateLabels[value] || value}</span>
  );
}
function ErrorBox({ error }: { error: string }) {
  return error ? (
    <div className="notice error" role="alert">
      {error}
    </div>
  ) : null;
}
const pending = (task: Task) => ["queued", "running"].includes(task.state);
const answer = (task: Task) =>
  String(task.result?.text || task.result?.answer || "");

export function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n");
  return (
    <div className="diff-view" aria-label="Изменения кода">
      <div className="diff-summary">
        <span className="diff-added">
          +
          {
            lines.filter((l) => l.startsWith("+") && !l.startsWith("+++"))
              .length
          }
        </span>
        <span className="diff-removed">
          −
          {
            lines.filter((l) => l.startsWith("-") && !l.startsWith("---"))
              .length
          }
        </span>
        <span>Unified diff</span>
      </div>
      <pre>
        {lines.slice(0, 6000).map((line, i) => (
          <div
            key={i}
            className={
              line.startsWith("@@")
                ? "diff-hunk"
                : line.startsWith("+")
                  ? "diff-add"
                  : line.startsWith("-")
                    ? "diff-remove"
                    : line.startsWith("diff ")
                      ? "diff-file"
                      : ""
            }
          >
            <span className="diff-number" aria-hidden="true">
              {i + 1}
            </span>
            <code>{line || " "}</code>
          </div>
        ))}
      </pre>
      {lines.length > 6000 && (
        <p className="notice">
          Показаны первые 6000 строк. Полный diff доступен в Gitea.
        </p>
      )}
    </div>
  );
}

export function CheckResult({ task }: { task: Task }) {
  const ci = task.result?.ci as
    | {
        passed?: boolean;
        command?: string[];
        exit_code?: number;
        log?: string;
        artifacts?: { name: string; size: number }[];
        scope?: string;
        log_truncated?: boolean;
      }
    | undefined;
  const passed =
    ci?.passed === true && !pending(task) && task.state === "succeeded";
  return (
    <div className="check-result">
      <div className="check-heading">
        <Icon name={passed ? "check" : "checks"} />
        <strong>
          {pending(task) && (task.kind === "ci" || !!ci)
            ? "Проверка выполняется"
            : !ci
              ? "Проверка не запускалась"
              : passed
                ? "Проверка пройдена"
                : ci.passed === false
                  ? "Проверка не пройдена"
                  : "Результат не подтверждён"}
        </strong>
      </div>
      {task.stale && (
        <div className="notice">
          Ветка изменилась. Результат относится только к указанному commit.
        </div>
      )}
      <p className="small muted">
        SHA:{" "}
        <code>
          {String(
            task.result?.checked_sha || task.checked_sha || task.source_sha,
          ).slice(0, 12)}
        </code>
      </p>
      {ci && (
        <>
          <div className="command-bar">
            <code>{ci.command?.join(" ") || "Команда не указана"}</code>
            <span>exit {ci.exit_code ?? "—"}</span>
          </div>
          <pre className="terminal-output">{ci.log || "Вывод отсутствует"}</pre>
          <p className="small muted">
            {ci.scope === "repository_snapshot"
              ? "Проверен поддерживаемый снимок репозитория."
              : "Проверены только выбранные файлы."}
            {ci.log_truncated ? " Журнал сокращён по лимиту." : ""}
          </p>
          {ci.artifacts?.map((a, i) => (
            <a
              key={i}
              className="artifact"
              href={
                "/api/tasks/" + encodeURIComponent(task.id) + "/artifacts/" + i
              }
              download
            >
              <Icon name="code" size={16} />
              {a.name}
              <span>{a.size} B ↓</span>
            </a>
          ))}
        </>
      )}
      <p className="small muted">
        Успех задачи AI не означает успешное прохождение тестов.
      </p>
    </div>
  );
}

export function Session({
  task,
  userId,
  settings,
  onOpen,
  onCreated,
  onCancel,
  back,
  drafts,
}: {
  task: Task;
  userId: number;
  settings: Settings;
  onOpen: (id: string) => Promise<void>;
  onCreated: (t: Task) => Promise<void>;
  onCancel: () => Promise<void>;
  back: () => void;
  drafts: Map<string, string>;
}) {
  const [thread, setThread] = useState<Task[]>([task]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("result");
  const draftKey = userId + ":" + (task.session_id || task.id);
  const lifetime = useRef(0);
  useEffect(() => {
    lifetime.current++;
    return () => {
      lifetime.current++;
    };
  }, [userId, task.id]);
  const [prompt, setPrompt] = useState(() => drafts.get(draftKey) || "");
  const [budget, setBudget] = useState(
    Math.min(Number(settings.max_budget) || 1, 1),
  );
  useEffect(() => {
    let valid = true;
    setThread([task]);
    api<{ tasks: Task[]; truncated: boolean }>("/tasks/" + task.id + "/thread")
      .then((r) => {
        if (valid) {
          setThread(r.tasks);
          if (r.truncated) setError("Показаны первые 100 шагов сессии.");
        }
      })
      .catch((e) => {
        if (valid) setError(e.message);
      });
    return () => {
      valid = false;
    };
  }, [task.id, task.state]);
  useEffect(() => {
    setPrompt(drafts.get(draftKey) || "");
  }, [draftKey]);
  const turns = thread.map((t) => (t.id === task.id ? task : t));
  if (!turns.some((t) => t.id === task.id)) turns.push(task);
  async function followUp() {
    const current = lifetime.current;
    setBusy(true);
    setError("");
    try {
      const next = await api<Task>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          repo: task.repo,
          branch: task.branch,
          kind: "question",
          prompt,
          files: task.files || [],
          budget: settings.provider === "local" ? 0 : budget,
          parent_task_id: task.id,
          project_rules: task.project_rules || [],
        }),
      });
      if (current !== lifetime.current) return;
      drafts.delete(draftKey);
      setPrompt("");
      await onCreated(next);
    } catch (e) {
      if (current === lifetime.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="session-workspace">
      <div className="session-bar">
        <button className="text-link" onClick={back}>
          <span aria-hidden="true">← </span>Все задачи
        </button>
        <span>
          <Icon name="branch" size={15} />
          {task.repo} / {task.branch}
        </span>
        <State value={task.state} />
      </div>
      <div className="session-columns">
        <div className="conversation">
          <div className="conversation-title">
            <span className="eyebrow">AI-СЕССИЯ</span>
            <h2>{(turns[0]?.prompt || "Работа с кодом").slice(0, 100)}</h2>
          </div>
          <div className="conversation-turns">
            {turns.map((t) => (
              <article className="conversation-turn" key={t.id}>
                <div className="user-message">
                  {t.prompt || "Запустить задачу"}
                  <small>
                    {new Date(t.created_at).toLocaleTimeString("ru-RU", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </small>
                </div>
                <div className="agent-message">
                  <span className="ai-mark">m</span>
                  <div>
                    <div className="agent-label">
                      Mango <State value={t.state} />
                    </div>
                    {answer(t) ? (
                      <div className="answer-text">{answer(t)}</div>
                    ) : (
                      <p className="muted">
                        {pending(t)
                          ? "Работа продолжается. Здесь появится сохранённый ответ."
                          : t.error || "Текстовый ответ отсутствует."}
                      </p>
                    )}
                    {t.id !== task.id && (
                      <button
                        className="text-link small"
                        onClick={() => void onOpen(t.id)}
                      >
                        Открыть результат шага ↗
                      </button>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
          <form
            className="session-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void followUp();
            }}
          >
            <ErrorBox error={error} />
            <textarea
              aria-label="Продолжение сессии"
              placeholder="Задайте следующий вопрос по этому коду…"
              maxLength={8000}
              value={prompt}
              onChange={(e) => {
                setPrompt(e.target.value);
                drafts.set(draftKey, e.target.value);
              }}
              required
            />
            <div className="composer-controls">
              <span>
                <Icon name="spark" size={14} />{" "}
                {settings.model || "Модель не настроена"}
              </span>
              {settings.provider === "local" ? <span>Локальная модель</span> : <label>
                Лимит ${" "}
                <input
                  aria-label="Бюджет продолжения"
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={Number(settings.max_budget) || 1}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                />
              </label>}
              {pending(task) ? (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await onCancel();
                    } catch (e) {
                      setError(String(e));
                    } finally {
                      setBusy(false);
                    }
                  }}
                  aria-label="Остановить задачу"
                >
                  ■ Стоп
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={busy || !prompt.trim() || !task.files?.length}
                >
                  {busy ? "Отправка…" : "Продолжить ↑"}
                </button>
              )}
            </div>
            <small className="muted">
              Контекст передаётся{" "}
              {settings.endpoint || "настроенному провайдеру"}. История
              ограничена последними шагами; текущая версия кода проверяется
              заново.
            </small>
          </form>
        </div>
        <aside className="session-evidence">
          <div className="filter-bar">
            {[
              ["result", "Результат"],
              ["checks", "Проверки"],
              ["activity", "Журнал"],
            ].map(([key, label]) => (
              <button
                key={key}
                className={"filter " + (tab === key ? "selected" : "")}
                aria-pressed={tab === key}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === "checks" ? (
            <CheckResult task={task} />
          ) : tab === "activity" ? (
            <div className="activity-list">
              {task.logs?.length ? (
                task.logs.map((l, i) => (
                  <div key={i}>
                    <span className="live-dot" />
                    <pre>{typeof l === "string" ? l : JSON.stringify(l)}</pre>
                  </div>
                ))
              ) : (
                <p className="muted">Записей пока нет.</p>
              )}
            </div>
          ) : (
            <>
              <h3>Контекст и результат</h3>
              {Boolean(task.result?.performance || task.result?.execution_metrics) && <details><summary>Время выполнения и ограничения измерений</summary><pre>{JSON.stringify({model:task.result?.performance, execution:task.result?.execution_metrics},null,2)}</pre><p>TTFT, загрузка модели и ожидание очереди показываются только при наличии измерений. Скорость не оценивает качество ответа.</p></details>}
              <div className="evidence-fact">
                <span>Исходный commit</span>
                <code>{task.source_sha?.slice(0, 12)}</code>
              </div>
              <div className="evidence-fact">
                <span>Проверенный commit</span>
                <code>
                  {String(
                    task.result?.checked_sha ||
                      task.checked_sha ||
                      "Не проверен",
                  ).slice(0, 12)}
                </code>
              </div>
              <div className="evidence-fact">
                <span>Расход</span>
                <span>
                  {task.estimated_cost == null
                    ? "Не определён"
                    : task.estimated_cost + " USD (оценка)"}
                </span>
              </div>
              <h4>Выбранные файлы</h4>
              {task.files?.map((f) => (
                <div className="context-file" key={f}>
                  <Icon name="code" size={15} />
                  <code>{f}</code>
                </div>
              ))}
              {safeLink(
                task.result?.pr_url || task.result?.pull_request_url,
              ) && (
                <a
                  className="primary result-pr"
                  href={safeLink(
                    task.result?.pr_url || task.result?.pull_request_url,
                  )}
                >
                  Открыть pull request ↗
                </a>
              )}
              {safeLink(task.result?.comment_url) && (
                <a
                  className="text-link"
                  href={safeLink(task.result?.comment_url)}
                >
                  Открыть ревью ↗
                </a>
              )}
              <div className="notice">
                Проверьте вывод AI и результаты тестов перед принятием
                изменений.
              </div>
            </>
          )}
        </aside>
      </div>
    </section>
  );
}

export function ChecksCenter({
  tasks,
  open,
  onNew,
}: {
  tasks: Task[];
  open: (id: string) => Promise<void>;
  onNew: () => void;
}) {
  const checks = tasks.filter((t) => t.kind === "ci" || t.result?.ci);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">DELIVERY / CHECKS</span>
          <h1>Проверки</h1>
          <p>Результат команды. Точная версия кода. Полный контекст.</p>
        </div>
        <button className="primary" onClick={onNew}>
          Запустить проверку +
        </button>
      </div>
      <div className="checks-grid">
        {checks.length ? (
          checks.map((t) => (
            <article className="panel" key={t.id}>
              <div className="section-heading">
                <div>
                  <strong>{t.repo}</strong>
                  <p className="small muted">
                    {new Date(t.created_at).toLocaleString("ru-RU")}
                  </p>
                </div>
                <button className="text-link" onClick={() => void open(t.id)}>
                  Открыть ↗
                </button>
              </div>
              <CheckResult task={t} />
            </article>
          ))
        ) : (
          <div className="empty">
            <Icon name="checks" size={36} />
            <h2>Проверки ещё не запускались</h2>
            <p>
              Выберите репозиторий, среду и команду. Здесь появятся реальные
              результаты.
            </p>
          </div>
        )}
      </div>
    </>
  );
}

type Finding = {
  rule: string;
  title: string;
  severity: string;
  category: string;
  path: string;
  line: number;
  confidence: string;
  remediation: string;
};
type ScanResult = {
  id: string;
  source_sha: string;
  created_at: string;
  result: {
    findings: Finding[];
    scanned_files: number;
    total_files: number;
    skipped_files: string[];
    complete: boolean;
    findings_truncated: boolean;
    limitations: string;
  };
};
type ScanState = {
  current_sha: string;
  scan: ScanResult | null;
  stale: boolean;
};
export function SecurityCenter({ repos }: { repos: Repo[] }) {
  const [repo, setRepo] = useState(repos[0]?.full_name || "");
  useEffect(() => {
    if (!repo && repos.length) setRepo(repos[0].full_name);
  }, [repos, repo]);
  const [branches, setBranches] = useState<string[]>([]);
  const [branch, setBranch] = useState("");
  const [data, setData] = useState<ScanState | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");
  const generation = useRef(0);
  const prefix =
    "/workbench/repos/" + repo.split("/").map(encodeURIComponent).join("/");
  useEffect(() => {
    let valid = true;
    generation.current++;
    setBranches([]);
    setBranch("");
    setData(null);
    if (repo)
      api<{ name: string }[]>(
        "/repos/" +
          repo.split("/").map(encodeURIComponent).join("/") +
          "/branches",
      )
        .then((r) => {
          if (valid) {
            setBranches(r.map((x) => x.name));
            setBranch(
              r.find(
                (x) =>
                  x.name ===
                  repos.find((p) => p.full_name === repo)?.default_branch,
              )?.name ||
                r[0]?.name ||
                "",
            );
          }
        })
        .catch((e) => {
          if (valid) setError(e.message);
        });
    return () => {
      valid = false;
      generation.current++;
    };
  }, [repo]);
  useEffect(() => {
    let valid = true;
    generation.current++;
    setData(null);
    setError("");
    if (branch) {
      setLoading(true);
      api<ScanState>(prefix + "/security?branch=" + encodeURIComponent(branch))
        .then((r) => {
          if (valid) setData(r);
        })
        .catch((e) => {
          if (valid) setError(e.message);
        })
        .finally(() => {
          if (valid) setLoading(false);
        });
    }
    return () => {
      valid = false;
      generation.current++;
    };
  }, [prefix, branch]);
  async function scan() {
    if (!data) return;
    const current = generation.current;
    setBusy(true);
    setError("");
    try {
      await api<ScanResult>(prefix + "/security", {
        method: "POST",
        body: JSON.stringify({ branch, expected_sha: data.current_sha }),
      });
      const next = await api<ScanState>(
        prefix + "/security?branch=" + encodeURIComponent(branch),
      );
      if (current === generation.current) setData(next);
    } catch (e) {
      if (current === generation.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const findings = data?.scan?.result.findings || [];
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">TRUST / SOURCE INSPECTION</span>
          <h1>Безопасность</h1>
          <p>Находки, которые стоит увидеть до следующего merge.</p>
        </div>
        <span className="scope-pill">
          <Icon name="lock" size={15} /> Без отправки кода AI
        </span>
      </div>
      <div className="panel security-controls">
        <label>
          Репозиторий
          <select
            aria-label="Репозиторий для проверки"
            value={repo}
            disabled={busy}
            onChange={(e) => setRepo(e.target.value)}
          >
            {repos.map((r) => (
              <option key={r.id}>{r.full_name}</option>
            ))}
          </select>
        </label>
        <label>
          Ветка
          <select
            aria-label="Ветка для проверки"
            value={branch}
            disabled={busy}
            onChange={(e) => setBranch(e.target.value)}
          >
            {branches.map((b) => (
              <option key={b}>{b}</option>
            ))}
          </select>
        </label>
        <button
          className="primary"
          disabled={busy || loading || !data}
          onClick={() => void scan()}
        >
          {busy ? "Проверка файлов…" : "Проверить код ↗"}
        </button>
      </div>
      <ErrorBox error={error} />
      {data?.stale && (
        <div className="notice">
          Ветка изменилась после проверки. Результат относится к предыдущему
          commit — запустите проверку заново.
        </div>
      )}
      {!data?.scan ? (
        <div className="empty grid-paper">
          <Icon name="shield" size={44} />
          <h2>
            {loading ? "Загружаем результаты…" : "Этот код ещё не проверен"}
          </h2>
          <p>Запустите проверку сигнатур секретов и опасных конструкций.</p>
          <small>Отсутствие отчёта не означает отсутствие уязвимостей.</small>
        </div>
      ) : (
        <>
          <div className="security-summary">
            <div>
              <span>ПРОВЕРЕНО ФАЙЛОВ</span>
              <strong>
                {data.scan.result.scanned_files}
                <small> / {data.scan.result.total_files}</small>
              </strong>
            </div>
            <div>
              <span>СИГНАТУРЫ СЕКРЕТОВ</span>
              <strong>
                {findings.filter((f) => f.category === "secret").length}
              </strong>
            </div>
            <div>
              <span>ТРЕБУЮТ РЕВЬЮ</span>
              <strong>
                {findings.filter((f) => f.category === "code").length}
              </strong>
            </div>
            <div>
              <span>COMMIT</span>
              <strong className="scan-sha">
                {data.scan.source_sha.slice(0, 8)}
              </strong>
              <small>
                {new Date(data.scan.created_at).toLocaleString("ru-RU")}
              </small>
            </div>
          </div>
          <div className="filter-bar">
            {[
              ["all", "Все находки"],
              ["secret", "Секреты"],
              ["code", "Код"],
            ].map(([k, l]) => (
              <button
                key={k}
                className={"filter " + (filter === k ? "selected" : "")}
                aria-pressed={filter === k}
                onClick={() => setFilter(k)}
              >
                {l}
              </button>
            ))}
          </div>
          <div className="findings-list">
            {findings
              .filter((f) => filter === "all" || f.category === filter)
              .map((f, i) => (
                <article className={"finding " + f.severity} key={i}>
                  <div className="finding-top">
                    <span className={"severity " + f.severity}>
                      {f.severity.toUpperCase()}
                    </span>
                    <code>
                      {f.path}:{f.line}
                    </code>
                  </div>
                  <h3>{f.title}</h3>
                  <p>{f.remediation}</p>
                  <small>
                    {f.confidence === "needs_review"
                      ? "Эвристика: применимость должен подтвердить человек."
                      : "Совпадение сигнатуры; значение скрыто, действительность ключа не проверялась."}
                  </small>
                </article>
              ))}
          </div>
          {!findings.length && (
            <div className="panel">
              <h3>Совпадений по этим правилам нет</h3>
              <p>Это не подтверждает отсутствие других уязвимостей.</p>
            </div>
          )}
          {!data.scan.result.complete && (
            <div className="notice">
              Покрытие неполное: пропущено файлов{" "}
              {data.scan.result.skipped_files.length}
              {data.scan.result.findings_truncated
                ? "; достигнут лимит находок"
                : ""}
              .
              <details>
                <summary>Пропущенные файлы</summary>
                <pre>
                  {data.scan.result.skipped_files.join("\n") ||
                    "Ограничен список находок."}
                </pre>
              </details>
            </div>
          )}
          <p className="security-scope">{data.scan.result.limitations}</p>
        </>
      )}
    </>
  );
}
