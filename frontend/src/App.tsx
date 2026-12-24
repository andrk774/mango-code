import { Acceptance } from './Acceptance';
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, safeLink } from "./api";
import type { User, Repo, Branch, Task, Settings } from "./types";
import { Icon } from "./Icon";
import { Users } from "./Users";
import { Repository, CreateRepository } from "./Repository";
import { Landing } from "./Landing";
import { Session, ChecksCenter, SecurityCenter } from "./Workbench";
import { Collaboration } from "./Collaboration";
import { ReviewsCenter } from "./Reviews";
import { Planning } from "./Planning";

const kinds: Record<string, string> = {
  question: "Вопрос по коду",
  review: "Проверка pull request",
  explain: "Объяснение ошибки CI",
  fix: "Подготовка исправления",
  ci: "Запуск проверок",
};
const states: Record<string, string> = {
  queued: "В очереди",
  running: "Выполняется",
  succeeded: "Завершена",
  failed: "Ошибка",
  cancelled: "Отменена",
  timed_out: "Время истекло",
};
const active = (t: Task) => ["queued", "running"].includes(t.state);
const date = (value: string) => new Date(value).toLocaleString("ru-RU");
function ErrorNotice({ error }: { error: string }) {
  return error ? (
    <div role="alert" className="notice error">
      {error}
    </div>
  ) : null;
}
function Badge({ state }: { state: string }) {
  return <span className={`badge ${state}`}>{states[state] || state}</span>;
}
function Json({ value }: { value: unknown }) {
  return (
    <pre>
      {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
    </pre>
  );
}

function CIResult({ value, taskId }: { value: unknown; taskId: string }) {
  if (!value || typeof value !== "object") return null;
  const ci = value as Record<string, unknown>;
  return (
    <section className="ci-result">
      <p>
        {ci.passed === true
          ? "Проверка пройдена"
          : ci.passed === false
            ? "Проверка не пройдена"
            : "Результат проверки неизвестен"}
      </p>
      <dl>
        <dt>Команда</dt>
        <dd>
          <code>
            {Array.isArray(ci.command)
              ? ci.command.map(String).join(" ")
              : "Нет данных"}
          </code>
        </dd>
        <dt>Код завершения</dt>
        <dd>{ci.exit_code == null ? "Нет данных" : String(ci.exit_code)}</dd>
      </dl>
      <Json value={ci.log || "Вывод отсутствует"} />
      {Array.isArray(ci.artifacts) && ci.artifacts.length > 0 && (
        <div>
          <h3>Артефакты проверки</h3>
          {ci.artifacts.map((artifact, index) =>
            artifact && typeof artifact.name === "string" ? (
              <p key={index}>
                <a
                  className="text-link"
                  download
                  href={`/api/tasks/${encodeURIComponent(taskId)}/artifacts/${index}`}
                >
                  {artifact.name}
                </a>
                {typeof artifact.size === "number" && (
                  <span className="small muted">
                    {" "}
                    · {artifact.size.toLocaleString("ru-RU")} байт
                  </span>
                )}
              </p>
            ) : null,
          )}
        </div>
      )}
      {ci.log_truncated === true && (
        <p className="small muted">Вывод сокращён из-за ограничения размера.</p>
      )}
      <p className="small muted">
        {ci.scope === "repository_snapshot"
          ? "Проверен полный поддерживаемый снимок репозитория на указанном SHA."
          : "В проверку включены только явно выбранные файлы."}
      </p>
    </section>
  );
}

export function App() {
  const drafts = useRef(new Map<string, string>());
  const [taskPreset, setTaskPreset] = useState({
    kind: "question",
    pr: 0,
    prompt: "",
    workflow: "general",
  });
  const [browsingRepo, setBrowsingRepo] = useState<Repo | null>(null);
  const [creatingRepo, setCreatingRepo] = useState(false);
  const [search, setSearch] = useState("");
  const [taskFilter, setTaskFilter] = useState("all");
  const sessionEpoch = useRef(0);
  const [user, setUser] = useState<User | null>(null),
    [starting, setStarting] = useState(true),
    [error, setError] = useState("");
  const [page, setPage] = useState("projects"),
    [repos, setRepos] = useState<Repo[]>([]),
    [tasks, setTasks] = useState<Task[]>([]),
    [settings, setSettings] = useState<Settings>({}),
    [selected, setSelected] = useState<Task | null>(null),
    [audit, setAudit] = useState<unknown[]>([]),
    [loading, setLoading] = useState(false),
    [repoForTask, setRepoForTask] = useState("");
  useEffect(() => {
    api<User>("/session")
      .then(setUser)
      .catch((e) => {
        if (!(e instanceof ApiError && e.status === 401)) setError(e.message);
      })
      .finally(() => setStarting(false));
  }, []);
  async function refresh() {
    const epoch = sessionEpoch.current;
    setLoading(true);
    setError("");
    try {
      const [r, t, s] = await Promise.all([
        api<Repo[]>("/repos"),
        api<Task[]>("/tasks"),
        api<Settings>("/settings"),
      ]);
      if (epoch !== sessionEpoch.current) return;
      setRepos(r);
      setTasks(t);
      setSettings(s);
    } catch (e) {
      if (epoch === sessionEpoch.current) handle(e);
    } finally {
      if (epoch === sessionEpoch.current) setLoading(false);
    }
  }
  function handle(e: unknown) {
    if (e instanceof ApiError && e.status === 401) {
      sessionEpoch.current++;
      drafts.current.clear();
      setUser(null);
      setSelected(null);
      setRepos([]);
      setTasks([]);
      setAudit([]);
      setSettings({});
      setRepoForTask("");
    }
    setError(e instanceof Error ? e.message : "Ошибка соединения");
  }
  useEffect(() => {
    if (user) void refresh();
  }, [user]);
  useEffect(() => {
    if (!user) return;
    let valid = true;
    const epoch = sessionEpoch.current;
    const current = () => valid && epoch === sessionEpoch.current;
    const timer = setInterval(() => {
      api<Task[]>("/tasks")
        .then((value) => {
          if (current()) setTasks(value);
        })
        .catch((e) => {
          if (current()) handle(e);
        });
      if (selected)
        api<Task>(`/tasks/${selected.id}`)
          .then((value) => {
            if (current()) setSelected(value);
          })
          .catch((e) => {
            if (!current()) return;
            setSelected(null);
            handle(e);
          });
    }, 4000);
    return () => {
      valid = false;
      clearInterval(timer);
    };
  }, [user, selected?.id]);
  async function openTask(id: string) {
    const epoch = sessionEpoch.current;
    setError("");
    try {
      const task = await api<Task>(`/tasks/${id}`);
      if (epoch !== sessionEpoch.current) return;
      setSelected(task);
      setPage("tasks");
    } catch (e) {
      if (epoch !== sessionEpoch.current) return;
      setSelected(null);
      handle(e);
    }
  }
  async function changePage(next: string) {
    const epoch = sessionEpoch.current;
    setPage(next);
    setError("");
    if (next === "history") {
      try {
        const entries = await api<unknown[]>("/audit");
        if (epoch === sessionEpoch.current) setAudit(entries);
      } catch (e) {
        if (epoch === sessionEpoch.current) handle(e);
      }
    }
  }
  async function logout() {
    try {
      await api("/session", { method: "DELETE" });
      sessionEpoch.current++;
      drafts.current.clear();
      setUser(null);
      setSelected(null);
      setRepos([]);
      setTasks([]);
      setAudit([]);
      setSettings({});
      setRepoForTask("");
      setPage("projects");
    } catch (e) {
      handle(e);
    }
  }
  if (starting)
    return (
      <div className="loading-screen" role="status">
        Mango Code · Загрузка…
      </div>
    );
  if (!user)
    return (
      <Login
        onLogin={(value) => {
          sessionEpoch.current++;
          setError("");
          setPage("projects");
          setUser(value);
        }}
        externalError={error}
      />
    );
  const currentRepo = repos.find((r) => r.full_name === repoForTask);
  function startTask(
    kind = "question",
    repo = repoForTask,
    pr = 0,
    prompt = "",
    workflow = "general",
  ) {
    setTaskPreset({ kind, pr, prompt, workflow });
    setRepoForTask(repo);
    setPage("new");
  }
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            void changePage("projects");
          }}
        >
          <span className="brand-mark">m</span>
          <span>
            Mango<span className="brand-code">Code</span>
          </span>
        </a>
        <div className="workspace-label">РАБОЧЕЕ ПРОСТРАНСТВО</div>
        <nav aria-label="Основная навигация">
          {[
            ["projects", "Проекты"],
            ["issues", "Планирование"],
            ["collaboration", "Код и доска"],
            ["tasks", "ИИ-задачи"],
            ["reviews", "Pull requests"],
            ["checks", "Проверки"],
            ["security", "Безопасность"],
            ["history", "История и расходы"],
            ["users", "Пользователи"],
            ["settings", "Настройки"],
          ].map(([key, title]) => (
            <button
              key={key}
              aria-label={title}
              className={
                page === key || (page === "new" && key === "tasks")
                  ? "nav-item selected"
                  : "nav-item"
              }
              aria-current={page === key ? "page" : undefined}
              onClick={() => void changePage(key)}
            >
              <Icon name={key} />
              <span className="nav-title">{title}</span>
              {(key === "history" || key === "users") && (
                <span className="nav-short" aria-hidden="true">
                  {key === "history" ? "История" : "Команда"}
                </span>
              )}
              {key === "tasks" && tasks.filter(active).length > 0 && (
                <b className="count">{tasks.filter(active).length}</b>
              )}
            </button>
          ))}
        </nav>
        <div className="recent-sessions">
          <div className="recent-heading">
            <span>СЕССИИ</span>
            <button aria-label="Новая AI-сессия" onClick={() => startTask()}>
              <Icon name="plus" size={16} />
            </button>
          </div>
          {tasks
            .filter((t) => !t.parent_task_id)
            .slice(0, 5)
            .map((t) => (
              <button
                key={t.id}
                className={
                  "recent-session " + (selected?.id === t.id ? "selected" : "")
                }
                onClick={() => void openTask(t.id)}
              >
                <Icon name="spark" size={16} />
                <span>
                  {t.prompt || kinds[t.kind] || t.kind}
                  <small>{t.repo.split("/").pop()}</small>
                </span>
                {active(t) && <span className="live-dot" />}
              </button>
            ))}
          {!tasks.length && (
            <p className="small muted">
              Ваш следующий шаг
              <br />
              начинается с вопроса.
            </p>
          )}
        </div>
        <div className="sidebar-bottom">
          <p>
            Закрытая платформа
            <br />
            <span>Код и команды под вашим контролем</span>
          </p>
          <div className="account">
            <span className="avatar">{user.login[0].toUpperCase()}</span>
            <div>
              <strong>{user.full_name || user.login}</strong>
              <small>@{user.login}</small>
            </div>
            <button
              className="icon-button"
              aria-label="Выйти"
              onClick={() => void logout()}
            >
              <Icon name="logout" />
            </button>
          </div>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <span>
            Пространство разработки <span className="separator">/</span>{" "}
            {page === "collaboration" ? "Код и доска" : page === "issues"
              ? "Планирование"
              : page === "reviews"
                ? "Pull requests"
                : page === "checks"
                  ? "Проверки"
                  : page === "security"
                    ? "Безопасность"
                    : page === "repository"
                      ? browsingRepo?.full_name
                      : page === "projects"
                        ? "Проекты"
                        : page === "tasks"
                          ? "ИИ-задачи"
                          : page === "new"
                            ? "Новая задача"
                            : page === "users"
                              ? "Пользователи"
                              : page === "history"
                                ? "История"
                                : "Настройки"}
          </span>
          <span className="pilot">
            <Icon name="lock" size={14} /> Приватное пространство
          </span>
          <button
            className="mobile-logout text-link"
            onClick={() => void logout()}
          >
            Выйти
          </button>
        </header>
        <div className="content">
          <ErrorNotice error={error} />
          <Collaboration key={user.id} repos={repos} active={page === "collaboration"} />
          {page === "issues" && (
            <Planning
              key={user.id}
              repos={repos}
              onPlan={(repo, prompt) => startTask("question", repo, 0, prompt, "plan")}
            />
          )}
          {page === "reviews" && (
            <ReviewsCenter key={user.id} repos={repos} onTask={startTask} />
          )}
          {page === "checks" && (
            <ChecksCenter
              tasks={tasks}
              open={openTask}
              onNew={() => startTask("ci")}
            />
          )}
          {page === "security" && (
            <SecurityCenter key={user.id} repos={repos} />
          )}
          {page === "repository" && browsingRepo && (
            <Repository
              key={browsingRepo.id}
              repo={browsingRepo}
              back={() => setPage("projects")}
            />
          )}
          {page === "users" && (
            <Users
              key={user.id}
              user={user}
              repos={repos}
              settings={settings}
            />
          )}
          {page === "projects" && (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</div>
                  <h1>Проекты</h1>
                  <p>Всё, над чем работает ваша команда, в одном месте.</p>
                </div>
                <button
                  className="secondary"
                  onClick={() => void refresh()}
                  disabled={loading}
                >
                  {loading ? "Обновление…" : "Обновить"}
                </button>
              </div>
              <div className="section-heading">
                <button
                  className="primary"
                  onClick={() => setCreatingRepo(!creatingRepo)}
                >
                  Новый репозиторий
                </button>
              </div>
              {creatingRepo && (
                <CreateRepository
                  cancel={() => setCreatingRepo(false)}
                  done={() => {
                    setCreatingRepo(false);
                    void refresh();
                  }}
                />
              )}
              <div className="intro-card">
                <div>
                  <span className="hero-label">
                    <Icon name="spark" size={16} /> ИИ рядом с вашим кодом
                  </span>
                  <h2>
                    Меньше рутины.
                    <br />
                    <em>Больше идей в коде.</em>
                  </h2>
                  <p>
                    От первого вопроса до проверенного pull request.
                    <br className="desktop" /> Вы задаёте направление — Mango
                    помогает с деталями.
                  </p>
                </div>
                <div className="code-art" aria-hidden="true">
                  <div className="art-window">
                    <span className="window-dots">● ● ●</span>
                    <span>mango / workspace</span>
                  </div>
                  <div className="art-flow">
                    <div>
                      <Icon name="code" />
                      <span>Ваш код</span>
                    </div>
                    <i />
                    <div className="flow-focus">
                      <Icon name="spark" />
                      <span>Mango AI</span>
                    </div>
                    <i />
                    <div>
                      <Icon name="branch" />
                      <span>Pull request</span>
                    </div>
                  </div>
                  <div className="art-caption">
                    <span className="line-number">01</span>
                    <code>
                      идея<span> → </span>изменение<span> → </span>ревью
                    </code>
                  </div>
                </div>
              </div>
              <div className="overview-stats" aria-label="Обзор пространства">
                <div>
                  <Icon name="projects" />
                  <span>
                    Репозитории<strong>{repos.length}</strong>
                  </span>
                </div>
                <div>
                  <Icon name="spark" />
                  <span>
                    В работе<strong>{tasks.filter(active).length}</strong>
                  </span>
                </div>
                <div>
                  <Icon name="check" />
                  <span>
                    Завершённые задачи
                    <strong>
                      {tasks.filter((t) => t.state === "succeeded").length}
                    </strong>
                  </span>
                </div>
                <div>
                  <Icon name="settings" />
                  <span>
                    Исполнитель
                    <strong className="status-word">
                      {settings.worker_available ? "На связи" : "Не подключён"}
                    </strong>
                  </span>
                </div>
              </div>
              <div className="section-heading">
                <h2>
                  Ваши репозитории <span className="muted">{repos.length}</span>
                </h2>
                <label className="search-field">
                  <Icon name="search" size={18} />
                  <input
                    aria-label="Поиск проектов"
                    placeholder="Найти проект…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
              </div>
              {loading && repos.length === 0 ? (
                <p role="status">Загрузка репозиториев…</p>
              ) : repos.length === 0 ? (
                <div className="empty">
                  <h3>Пока нет доступных проектов</h3>
                  <p>
                    Создайте репозиторий в Gitea или попросите владельца команды
                    пригласить вас.
                  </p>
                  {safeLink(settings.gitea_url) && (
                    <a
                      href={safeLink(settings.gitea_url)}
                      className="text-link"
                    >
                      Открыть Gitea
                    </a>
                  )}
                </div>
              ) : (
                <div className="repo-grid">
                  {repos
                    .filter((repo) =>
                      `${repo.full_name} ${repo.description || ""}`
                        .toLowerCase()
                        .includes(search.toLowerCase()),
                    )
                    .map((repo) => (
                      <article className="repo-card" key={repo.id}>
                        <div className="repo-icon" aria-hidden="true">
                          <Icon name="code" size={24} />
                        </div>
                        <h3>{repo.full_name}</h3>
                        <p>{repo.description || "Git-репозиторий команды"}</p>
                        <div className="repo-meta">
                          <span>
                            <Icon name="branch" size={15} />{" "}
                            {repo.default_branch}
                          </span>
                          <span>
                            {repo.permissions?.push
                              ? "Чтение и запись"
                              : "Чтение"}
                          </span>
                        </div>
                        <div className="card-actions">
                          <button
                            className="primary"
                            onClick={() => {
                              setRepoForTask(repo.full_name);
                              startTask("question", repo.full_name);
                            }}
                          >
                            <Icon name="plus" size={16} /> Создать задачу
                          </button>
                          <button
                            onClick={() => {
                              setBrowsingRepo(repo);
                              setPage("repository");
                            }}
                            className="text-link"
                          >
                            Код и PR
                          </button>
                        </div>
                      </article>
                    ))}
                </div>
              )}
              {repos.length > 0 &&
                !repos.some((repo) =>
                  `${repo.full_name} ${repo.description || ""}`
                    .toLowerCase()
                    .includes(search.toLowerCase()),
                ) && (
                  <div className="empty">
                    <Icon name="search" size={32} />
                    <h3>Ничего не найдено</h3>
                    <p>Попробуйте другое название проекта.</p>
                    <button className="secondary" onClick={() => setSearch("")}>
                      Сбросить поиск
                    </button>
                  </div>
                )}
            </>
          )}
          {page === "tasks" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>AI-сессии</h1>
                  <p>
                    Ход работы, результаты и проверки конкретной версии кода.
                  </p>
                </div>
                <button className="primary" onClick={() => startTask()}>
                  Новая задача
                </button>
              </div>
              {selected ? (
                <Session
                  task={selected}
                  userId={user.id}
                  settings={settings}
                  drafts={drafts.current}
                  onOpen={openTask}
                  onCreated={async (t) => {
                    setSelected(t);
                    await refresh();
                  }}
                  back={() => setSelected(null)}
                  onCancel={async () => {
                    try {
                      await api(`/tasks/${selected.id}/cancel`, {
                        method: "POST",
                      });
                      await openTask(selected.id);
                      await refresh();
                    } catch (e) {
                      handle(e);
                    }
                  }}
                />
              ) : (
                <>
                  <div className="session-starters">
                    {[
                      [
                        "code",
                        "Разобраться в проекте",
                        "Объясни архитектуру проекта и предложи, с каких файлов начать изучение.",
                        "general",
                      ],
                      [
                        "issues",
                        "Составить план",
                        "Предложи пошаговый план улучшения выбранного кода: изменения, риски и критерии проверки. Пока не изменяй файлы.",
                        "plan",
                      ],
                      [
                        "spark",
                        "Улучшить документацию",
                        "Проверь документацию выбранных файлов и предложи конкретные улучшения с примерами.",
                        "docs",
                      ],
                    ].map(([icon, title, prompt, workflow]) => (
                      <button
                        key={title}
                        className="starter-card"
                        onClick={() =>
                          startTask("question", repoForTask, 0, prompt, workflow)
                        }
                      >
                        <Icon name={icon} />
                        <span>
                          <strong>{title}</strong>
                          <small>Выберите код и уточните задачу ↗</small>
                        </span>
                      </button>
                    ))}
                  </div>
                  <div className="filter-bar" aria-label="Фильтр задач">
                    {[
                      ["all", "Все задачи"],
                      ["active", "В работе"],
                      ["succeeded", "Завершённые"],
                      ["failed", "С ошибкой"],
                    ].map(([key, label]) => (
                      <button
                        key={key}
                        aria-pressed={taskFilter === key}
                        className={
                          taskFilter === key ? "filter selected" : "filter"
                        }
                        onClick={() => setTaskFilter(key)}
                      >
                        {label}
                        <span>
                          {
                            tasks.filter(
                              (t) =>
                                key === "all" ||
                                (key === "active"
                                  ? active(t)
                                  : key === "failed"
                                    ? ["failed", "timed_out"].includes(t.state)
                                    : t.state === key),
                            ).length
                          }
                        </span>
                      </button>
                    ))}
                  </div>
                  <TaskList
                    tasks={tasks.filter(
                      (t) =>
                        taskFilter === "all" ||
                        (taskFilter === "active"
                          ? active(t)
                          : taskFilter === "failed"
                            ? ["failed", "timed_out"].includes(t.state)
                            : t.state === taskFilter),
                    )}
                    open={openTask}
                  />
                </>
              )}
            </>
          )}
          {page === "new" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Новая задача</h1>
                  <p>Укажите, с каким кодом и результатом нужно работать.</p>
                </div>
                <button className="secondary" onClick={() => setPage("tasks")}>
                  К списку задач
                </button>
              </div>
              <NewTask
                key={
                  user.id +
                  ":" +
                  taskPreset.kind +
                  ":" +
                  taskPreset.pr +
                  ":" +
                  repoForTask
                }
                initialKind={taskPreset.kind}
                initialPr={taskPreset.pr}
                initialPrompt={taskPreset.prompt}
                initialWorkflow={taskPreset.workflow}
                repos={repos}
                tasks={tasks}
                initialRepo={currentRepo?.full_name || repoForTask}
                settings={settings}
                created={async (t) => {
                  setSelected(t);
                  setPage("tasks");
                  await refresh();
                }}
              />
            </>
          )}
          {page === "settings" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>Настройки пространства</h1>
                  <p>
                    Параметры задаёт администратор сервера. Секреты здесь не
                    отображаются.
                  </p>
                </div>
              </div>
              <div className="settings-grid">
                <section className="panel">
                  <h2>Провайдер модели</h2>
                  <dl>
                    <dt>Модель</dt>
                    <dd>{settings.model || "Не настроена"}</dd>
                    <dt>Получатель кода</dt>
                    <dd>{settings.endpoint || "Не настроен"}</dd>
                    <dt>Подключение</dt>
                    <dd>
                      {settings.provider_configured
                        ? "Настроено; доступность проверяется при запросе"
                        : "Провайдер не настроен"}
                    </dd>
                    <dt>Worker</dt>
                    <dd>
                      {settings.worker_available
                        ? "На связи"
                        : "Нет доступного исполнителя"}
                    </dd>
                  </dl>
                  <p className="notice">
                    Контекст выбранных файлов и задача передаются указанному
                    провайдеру. Не включайте секреты в запрос.
                  </p>
                </section>
                <section className="panel">
                  <h2>Лимиты</h2>
                  <dl>
                    <dt>Бюджет задания</dt>
                    <dd>{settings.provider === "local" ? "Локальная модель" : settings.max_budget ?? "Задаётся сервером"}</dd>
                    <dt>Параллельные задания</dt>
                    <dd>{settings.max_parallel ?? "Задаётся сервером"}</dd>
                    <dt>Размер контекста</dt>
                    <dd>{settings.max_context_chars ?? "Задаётся сервером"}</dd>
                  </dl>
                  <h2>Участники и права</h2>
                  <p>
                    Аккаунты и прямые права проектов доступны в разделе
                    «Пользователи». Команды и организации управляются в Gitea.
                  </p>
                  <p>
                    <button
                      className="secondary"
                      onClick={() => void changePage("users")}
                    >
                      Управление пользователями
                    </button>
                  </p>
                  {safeLink(settings.gitea_url) && (
                    <a
                      className="text-link"
                      href={safeLink(settings.gitea_url)}
                    >
                      Перейти в Gitea
                    </a>
                  )}
                </section>
              </div>
            </>
          )}
          {page === "history" && (
            <>
              <div className="page-heading">
                <div>
                  <h1>История и расходы</h1>
                  <p>
                    Фактическое использование и оценка стоимости показаны
                    раздельно.
                  </p>
                </div>
              </div>
              <section className="panel">
                <h2>Расходы по задачам</h2>
                {tasks.length === 0 ? (
                  <p className="muted">Заданий пока нет.</p>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Задача</th>
                          <th>Состояние</th>
                          <th>Использование</th>
                          <th>Оценка стоимости</th>
                        </tr>
                      </thead>
                      <tbody>
                        {tasks.map((t) => (
                          <tr key={t.id}>
                            <td>
                              <button
                                className="text-link"
                                onClick={() => void openTask(t.id)}
                              >
                                {kinds[t.kind] || t.kind}
                                <small>{t.repo}</small>
                              </button>
                            </td>
                            <td>
                              <Badge state={t.state} />
                            </td>
                            <td>
                              {t.usage == null
                                ? "Данные недоступны"
                                : JSON.stringify(t.usage)}
                            </td>
                            <td>
                              {t.estimated_cost == null
                                ? "Не определена"
                                : `${t.estimated_cost} USD (оценка)`}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
              <section className="panel audit">
                <h2>Журнал действий</h2>
                {audit.length ? (
                  audit.map((entry, i) => <Json key={i} value={entry} />)
                ) : (
                  <p className="muted">Нет доступных записей.</p>
                )}
              </section>
            </>
          )}
        </div>
        <footer>
          Mango Code <span>Git · Проверки · ИИ-задачи</span>
        </footer>
      </main>
    </div>
  );
}

function Login({
  onLogin,
  externalError,
}: {
  onLogin: (u: User) => void;
  externalError: string;
}) {
  const [oauthEnabled, setOauthEnabled] = useState(false);
  useEffect(() => {
    let valid = true;
    fetch("/auth/gitea/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((v) => {
        if (valid) setOauthEnabled(v?.enabled === true);
      })
      .catch(() => {});
    return () => {
      valid = false;
    };
  }, []);
  const [token, setToken] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const user = await api<User>("/session", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
      setToken("");
      onLogin(user);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось войти");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Landing>
      <div className="login-page">
        <div className="login-story">
          <div className="brand">
            <span className="brand-mark">m</span>Mango
            <span className="brand-code">Code</span>
          </div>
          <div>
            <div className="eyebrow">ПРОСТРАНСТВО ВАШЕЙ КОМАНДЫ</div>
            <h1>
              От идеи
              <br />к проверенному
              <br />
              <em>изменению.</em>
            </h1>
            <p>
              Репозитории, совместная разработка
              <br />и ИИ-помощник рядом с вашим кодом.
            </p>
          </div>
          <span className="muted">
            Закрытая платформа для приглашённых команд
          </span>
        </div>
        <section className="login-card">
          <span className="eyebrow">ДОБРО ПОЖАЛОВАТЬ</span>
          <h2>Вход в Mango Code</h2>
          <p>
            Используйте персональный токен своего аккаунта Gitea. Отдельный
            пароль не нужен.
          </p>
          <ErrorNotice error={error || externalError} />
          {oauthEnabled && (
            <p>
              <a className="primary" href="/auth/gitea/start">
                Войти через Gitea
              </a>
            </p>
          )}
          <form onSubmit={submit}>
            <label htmlFor="token">Персональный токен Gitea</label>
            <input
              id="token"
              type="password"
              autoComplete="off"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Введите токен"
            />
            <button className="primary" disabled={busy || !token.trim()}>
              {busy ? "Проверка доступа…" : "Войти в пространство"}
            </button>
          </form>
          <details>
            <summary>Где получить токен?</summary>
            <p>
              В Gitea откройте настройки аккаунта → Приложения → Токены доступа.
              Выберите только нужные репозитории и минимальные права, описанные
              в README платформы. Для обычной работы используйте токен
              участника; управление аккаунтами требует административного токена
              с правами admin.
            </p>
          </details>
          <p className="small muted">
            Токен отправляется вашему серверу для проверки прав. Он не
            сохраняется в хранилище браузера.
          </p>
        </section>
      </div>
    </Landing>
  );
}

function TaskList({
  tasks,
  open,
}: {
  tasks: Task[];
  open: (id: string) => Promise<void>;
}) {
  return tasks.length ? (
    <div className="task-list">
      {tasks.map((t) => (
        <button className="task-row" key={t.id} onClick={() => void open(t.id)}>
          <div>
            <strong>{kinds[t.kind] || t.kind}</strong>
            <span>{t.repo}</span>
          </div>
          <code>{t.source_sha?.slice(0, 8)}</code>
          <Badge state={t.state} />
          <time>{date(t.created_at)}</time>
        </button>
      ))}
    </div>
  ) : (
    <div className="empty">
      <h2>Здесь появятся ваши задачи</h2>
      <p>Задайте вопрос по коду или запустите проверку pull request.</p>
    </div>
  );
}

function TaskDetail({
  task,
  back,
  cancel,
}: {
  task: Task;
  back: () => void;
  cancel: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const result = task.result || {};
  const pr = safeLink(result.pr_url || result.pull_request_url);
  return (
    <section className="panel task-detail">
      <div className="detail-heading">
        <button className="text-link" onClick={back}>
          Все задачи
        </button>
        <Badge state={task.state} />
      </div>
      <h2>{kinds[task.kind] || task.kind}</h2>
      <p>
        {task.repo} · {task.branch}
      </p>
      <dl className="sha-list">
        <dt>Исходный SHA</dt>
        <dd>
          <code>{task.source_sha}</code>
        </dd>
        {Boolean(task.result_sha || result.result_sha) && (
          <>
            <dt>SHA результата</dt>
            <dd>
              <code>{String(task.result_sha || result.result_sha)}</code>
            </dd>
          </>
        )}
        {Boolean(task.checked_sha || result.checked_sha) && (
          <>
            <dt>SHA проверки</dt>
            <dd>
              <code>{String(task.checked_sha || result.checked_sha)}</code>
            </dd>
          </>
        )}
      </dl>
      {task.prompt && <p className="prompt">{task.prompt}</p>}
      {active(task) && (
        <div className="progress-block">
          <label htmlFor="task-progress">
            Ход выполнения: {task.progress ?? 0}%
          </label>
          <progress id="task-progress" max="100" value={task.progress ?? 0} />
          <button
            className="danger"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await cancel();
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "Отмена…" : "Отменить задачу"}
          </button>
        </div>
      )}
      <ErrorNotice error={task.error || ""} />
      {task.result && (
        <div className="result">
          <h3>Результат</h3>
          <Json
            value={
              result.answer ||
              result.review ||
              result.explanation ||
              result.summary ||
              result.text ||
              result
            }
          />
          {Array.isArray(result.sources) && (
            <div className="result-sources">
              <h3>Использованные файлы</h3>
              {result.sources.map(
                (
                  source: {
                    path?: string;
                    url?: string;
                    line_start?: number;
                    line_end?: number;
                  },
                  index: number,
                ) =>
                  safeLink(source.url) ? (
                    <p key={index}>
                      <a className="text-link" href={safeLink(source.url)}>
                        {source.path} · строки {source.line_start}–
                        {source.line_end}
                      </a>
                    </p>
                  ) : null,
              )}
            </div>
          )}
          {Boolean(result.ci) && (
            <details open>
              <summary>Результат CI на указанном SHA</summary>
              <CIResult value={result.ci} taskId={task.id} />
            </details>
          )}
          {safeLink(result.comment_url) && (
            <p>
              <a className="text-link" href={safeLink(result.comment_url)}>
                Комментарий к pull request
              </a>
            </p>
          )}
          {pr && (
            <a className="primary inline" href={pr}>
              Открыть pull request
            </a>
          )}
          {task.kind !== "ci" && (
            <p className="small muted">
              Вывод модели требует проверки человеком. Успех задачи не означает
              успешный CI.
            </p>
          )}
        </div>
      )}
      <Acceptance task={task} />
      <details open className="logs">
        <summary>Журнал выполнения</summary>
        {task.logs?.length ? (
          task.logs.map((line, i) => <Json key={i} value={line} />)
        ) : (
          <p className="muted">Записей пока нет.</p>
        )}
      </details>
    </section>
  );
}

function NewTask({
  initialKind = "question",
  initialPr = 0,
  initialPrompt = "",
  initialWorkflow = "general",
  repos,
  tasks,
  initialRepo,
  settings,
  created,
}: {
  initialKind?: string;
  initialPr?: number;
  initialPrompt?: string;
  initialWorkflow?: string;
  repos: Repo[];
  tasks: Task[];
  initialRepo: string;
  settings: Settings;
  created: (t: Task) => Promise<void>;
}) {
  const [repo, setRepo] = useState(initialRepo || repos[0]?.full_name || ""),
    [branches, setBranches] = useState<Branch[]>([]),
    [branch, setBranch] = useState(""),
    [kind, setKind] = useState(initialKind),
    [workflow, setWorkflow] = useState(initialWorkflow),
    [projectRules, setProjectRules] = useState(""),
    [criteria, setCriteria] = useState(""),
    [requireCheck, setRequireCheck] = useState(false),
    [prompt, setPrompt] = useState(initialPrompt),
    [files, setFiles] = useState(""),
    [newFiles, setNewFiles] = useState(""),
    [maxAttempts, setMaxAttempts] = useState(1),
    [wholeContext, setWholeContext] = useState(false),
    [runtime, setRuntime] = useState("python"),
    [pr, setPr] = useState(initialPr ? String(initialPr) : ""),
    [ciCommand, setCiCommand] = useState(""),
    [ciTaskId, setCiTaskId] = useState(""),
    [budget, setBudget] = useState(String(settings.max_budget ?? 1)),
    [busy, setBusy] = useState(false),
    [branchLoading, setBranchLoading] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    let valid = true;
    setBranches([]);
    setBranch("");
    setCiTaskId("");
    if (!repo) return;
    setBranchLoading(true);
    api<Branch[]>(
      `/repos/${repo.split("/").map(encodeURIComponent).join("/")}/branches`,
    )
      .then((b) => {
        if (valid) {
          setBranches(b);
          setBranch(
            b.find(
              (x) =>
                x.name ===
                repos.find((r) => r.full_name === repo)?.default_branch,
            )?.name ||
              b[0]?.name ||
              "",
          );
        }
      })
      .catch((e) => {
        if (valid) setError(e.message);
      })
      .finally(() => {
        if (valid) setBranchLoading(false);
      });
    return () => {
      valid = false;
    };
  }, [repo]);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      let command: string[] | undefined;
      if (kind === "ci" || (kind === "fix" && ciCommand.trim())) {
        try {
          command = JSON.parse(ciCommand);
        } catch {
          throw new Error(
            'Укажите команду как JSON-массив, например ["python", "app.py"].',
          );
        }
        if (
          !Array.isArray(command) ||
          command.length < 1 ||
          command.length > 32 ||
          command.some((arg) => typeof arg !== "string" || !arg.length)
        )
          throw new Error(
            "Команда должна содержать от 1 до 32 непустых строк-аргументов.",
          );
      }
      if (
        kind === "fix" &&
        newFiles.split("\n").filter((s) => s.trim()).length > 12
      )
        throw new Error("Можно разрешить не более 12 новых файлов.");
      const contextFiles = files
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      if (contextFiles.length < 1 || contextFiles.length > 24)
        throw new Error("Укажите от 1 до 24 файлов.");
      const rules = kind === "ci" ? [] : projectRules.split("\n").map((s) => s.trim()).filter(Boolean);
      if (rules.length > 4 || new Set(rules).size !== rules.length)
        throw new Error("Укажите до четырёх разных файлов правил.");
      const acceptance = criteria.split("\n").map(s=>s.trim()).filter(Boolean).map((text,i)=>({id:'manual-'+i,type:'manual',text}));
      if(acceptance.length>19 || acceptance.some(c=>c.text.length>500)) throw new Error('Не более 19 критериев, до 500 символов каждый.');
      if(requireCheck && (kind==='ci'||kind==='fix')) {
        if(!command) throw new Error('Для критерия проверки нужна CI-команда.');
        acceptance.push({id:'project-check',type:'check',text:'Проверка проекта прошла на SHA результата'});
      }
      const next = await api<Task>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          repo,
          branch,
          kind,
          workflow,
          project_rules: rules,
          acceptance,
          context_scope:
            kind !== "ci" && wholeContext ? "repository" : "selected",
          prompt,
          files: contextFiles,
          budget: settings.provider === "local" || kind === "ci" ? 0 : Number(budget),
          ...(kind === "review" ? { pr_number: Number(pr) } : {}),
          ...(kind === "ci" || kind === "fix"
            ? { ci_command: command, ci_runtime: runtime }
            : {}),
          ...(kind === "fix"
            ? {
                max_attempts: maxAttempts,
                new_files: newFiles
                  .split("\n")
                  .map((s) => s.trim())
                  .filter(Boolean),
              }
            : {}),
          ...(kind === "explain" ? { ci_task_id: ciTaskId } : {}),
        }),
      });
      if (mounted.current) await created(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось создать задачу");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="new-task-grid" onSubmit={submit}>
      <section className="panel">
        <ErrorNotice error={error} />
        <label htmlFor="repo">Репозиторий</label>
        <select
          id="repo"
          value={repo}
          onChange={(e) => {
            setRepo(e.target.value);
            setError("");
          }}
          required
        >
          {!repos.length && (
            <option value="">Нет доступных репозиториев</option>
          )}
          {repos.map((r) => (
            <option key={r.id} value={r.full_name}>
              {r.full_name}
            </option>
          ))}
        </select>
        <label htmlFor="branch">Ветка</label>
        <select
          id="branch"
          value={branch}
          onChange={(e) => setBranch(e.target.value)}
          required
          disabled={branchLoading}
        >
          {!branches.length && (
            <option value="">
              {branchLoading ? "Загрузка…" : "Веток нет"}
            </option>
          )}
          {branches.map((b) => (
            <option key={b.name}>{b.name}</option>
          ))}
        </select>
        <label htmlFor="kind">Что нужно сделать?</label>
        <select
          id="kind"
          value={kind}
          onChange={(e) => { setKind(e.target.value); setWorkflow("general"); }}
        >
          {Object.entries(kinds).map(([key, title]) => (
            <option key={key} value={key}>
              {title}
            </option>
          ))}
        </select>
        {(kind === "question" || kind === "fix") && <>
          <label htmlFor="workflow">Сценарий</label>
          <select id="workflow" value={workflow} onChange={(e) => setWorkflow(e.target.value)}>
            <option value="general">Общая задача</option>
            {kind === "question" && <option value="plan">План без изменений</option>}
            <option value="docs">Документация и API</option>
            <option value="tests">Регрессионные тесты</option>
          </select>
        </>}
        {kind === "review" && (
          <>
            <label htmlFor="pr">Номер pull request</label>
            <input
              id="pr"
              type="number"
              min="1"
              step="1"
              value={pr}
              onChange={(e) => setPr(e.target.value)}
              required
            />
          </>
        )}
        {(kind === "ci" || kind === "fix") && (
          <>
            <label htmlFor="ci-runtime">Среда проверки</label>
            <select
              id="ci-runtime"
              value={runtime}
              onChange={(e) => setRuntime(e.target.value)}
            >
              <option value="python">Python</option>
              <option value="node">Node.js</option>
              <option value="go">Go</option>
            </select>
            <label htmlFor="ci-command">
              Команда проверки, JSON-массив аргументов
            </label>
            <textarea
              id="ci-command"
              rows={3}
              required={kind === "ci"}
              value={ciCommand}
              onChange={(e) => setCiCommand(e.target.value)}
              placeholder={'["python", "app.py"]'}
            />
            <p className="small muted">
              Команда выполняется в изолированной среде без сети. Укажите
              программу и каждый аргумент отдельно. Конвейеры оболочки не
              добавляются автоматически.
            </p>
          </>
        )}
        {kind === "explain" && (
          <>
            <label htmlFor="ci-task">Результат предыдущей проверки</label>
            <select
              id="ci-task"
              value={ciTaskId}
              onChange={(e) => setCiTaskId(e.target.value)}
              required
            >
              <option value="">Выберите завершённую проверку</option>
              {tasks
                .filter((t) => t.repo === repo && t.result?.ci)
                .map((t) => (
                  <option key={t.id} value={t.id}>
                    {date(t.created_at)} · {t.source_sha.slice(0, 8)} ·{" "}
                    {states[t.state] || t.state}
                  </option>
                ))}
            </select>
            <p className="small muted">
              Сервис получает журнал выбранной задачи и повторно проверяет
              доступ. Если список пуст, сначала выполните CI в этом репозитории.
            </p>
          </>
        )}
        <label htmlFor="acceptance-criteria">Критерии результата, по одному на строку</label>
        <textarea id="acceptance-criteria" rows={3} value={criteria} onChange={e=>setCriteria(e.target.value)} placeholder="Что нужно проверить перед завершением" />
        {(kind==='ci'||kind==='fix')&&<label><input type="checkbox" checked={requireCheck} onChange={e=>setRequireCheck(e.target.checked)} />Требовать успешную CI-проверку результата</label>}
        <label htmlFor="prompt">
          {kind === "explain" ? "Ошибка CI и вопрос" : "Описание задачи"}
        </label>
        <textarea
          id="prompt"
          rows={5}
          maxLength={8000}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          required
          placeholder="Например: объясни, как проверяются права доступа в этих файлах"
        />
        <label htmlFor="files">
          Файлы для контекста <span className="muted">по одному на строку</span>
        </label>
        {kind !== "ci" && (
          <label>
            <input
              type="checkbox"
              checked={wholeContext}
              onChange={(e) => setWholeContext(e.target.checked)}
            />
            Весь текстовый репозиторий (в пределах лимита контекста)
            <span className="small muted">
              {" "}
              Список ниже ограничивает файлы для изменения. Бинарные, секретные
              и слишком большие снимки отклоняются.
            </span>
          </label>
        )}
        <textarea
          id="files"
          required
          rows={3}
          value={files}
          onChange={(e) => setFiles(e.target.value)}
          placeholder={"src/auth.py\nsrc/routes.py"}
        />
        {kind !== "ci" && <>
          <label htmlFor="project-rules">Правила проекта — до четырёх файлов</label>
          <textarea id="project-rules" rows={2} value={projectRules}
            onChange={(e) => setProjectRules(e.target.value)} placeholder={"AGENTS.md\n.mango/rules.md"} />
          <p className="small muted">Необязательно. Содержимое читается из той же версии проекта и передаётся выбранной модели.</p>
        </>}
        {kind === "fix" && (
          <>
            <label>
              Попытки исправления
              <select
                value={maxAttempts}
                onChange={(e) => setMaxAttempts(Number(e.target.value))}
              >
                <option value={1}>1 попытка</option>
                <option value={2}>До 2 попыток</option>
                <option value={3}>До 3 попыток</option>
              </select>
            </label>
            <label htmlFor="new-files">
              Разрешённые новые файлы{" "}
              <span className="muted">необязательно, до 12 путей</span>
            </label>
            <textarea
              id="new-files"
              rows={3}
              value={newFiles}
              onChange={(e) => setNewFiles(e.target.value)}
              placeholder="tests/test_auth.py"
            />
            <p className="small muted">
              Агент сможет создавать только перечисленные здесь новые файлы.
            </p>
          </>
        )}
        {settings.provider === "local" || kind === "ci" ? (
          <p>Без расходов на API. Действуют ограничения времени, памяти и числа попыток.</p>
        ) : <>
        <label htmlFor="budget">Предельная стоимость, USD</label>
        <input
          id="budget"
          type="number"
          min="0.01"
          max={settings.max_budget}
          step="0.01"
          value={budget}
          onChange={(e) => setBudget(e.target.value)}
          required
        /></>}
        <button className="primary" disabled={busy || !branch || !repo}>
          {busy ? "Создание задачи…" : "Поставить в очередь"}
        </button>
      </section>
      <aside className="panel task-context">
        <span className="eyebrow">ПЕРЕД ЗАПУСКОМ</span>
        <h2>Контекст и ограничения</h2>
        <dl>
          <dt>Модель</dt>
          <dd>{settings.model_roles?.[workflow === "plan" ? "plan" : kind] || settings.model || "Не настроена"}</dd>
          <dt>Куда отправляется код</dt>
          <dd>{settings.endpoint || "Провайдер не настроен"}</dd>
          <dt>Исполнитель</dt>
          <dd>
            {settings.worker_available ? "На связи" : "Сейчас недоступен"}
          </dd>
        </dl>
        {!settings.provider_configured && kind !== "ci" && (
          <p className="notice">
            Провайдер не настроен. Выполнение ИИ-задачи потребует серверной
            настройки модели и ключа.
          </p>
        )}
        {!settings.worker_available && (
          <p className="notice">
            Задача может ожидать запуска worker в очереди.
          </p>
        )}
        <p>
          Сервис зафиксирует SHA выбранной версии. Права доступа повторно
          проверяются перед выполнением и публикацией результата.
        </p>
        {kind === "fix" && (
          <p>
            Изменения публикуются в отдельной ветке и PR. Слияние выполняет
            человек.
          </p>
        )}
        <p className="small muted">
          Не добавляйте пароли, токены и другие секреты в описание или контекст.
        </p>
      </aside>
    </form>
  );
}
