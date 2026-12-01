import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, safeLink } from "./api";
import { Icon } from "./Icon";
import type { Repo, User, Settings } from "./types";

type Account = {
  id: number;
  login: string;
  full_name: string;
  email: string;
  role: "admin" | "member";
  enabled: boolean;
};
type Member = {
  id: number;
  login: string;
  full_name: string;
  permission: string;
  protected: boolean;
};
type Page<T> = {
  items: T[];
  has_more: boolean;
  page: number;
  note?: string;
  owner?: string;
};
const roleNames: Record<string, string> = {
  read: "Читатель",
  write: "Разработчик",
  admin: "Администратор проекта",
  owner: "Владелец",
  none: "Нет доступа",
};
const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Не удалось сохранить изменения";

export function Users({
  user,
  repos,
  settings,
}: {
  user: User;
  repos: Repo[];
  settings: Settings;
}) {
  const [tab, setTab] = useState(user.is_admin ? "accounts" : "access");
  return (
    <>
      <div className="page-heading users-heading">
        <div>
          <div className="eyebrow">КОМАНДА И ДОСТУП</div>
          <h1>Пользователи и роли</h1>
          <p>Люди в пространстве и их возможности в каждом проекте.</p>
        </div>
        <span className="pilot">
          <Icon name="lock" size={16} />
          {user.is_admin ? "Администратор платформы" : "Участник"}
        </span>
      </div>
      <div className="role-guide">
        <article>
          <Icon name="projects" />
          <h3>Читатель</h3>
          <p>Просмотр кода и вопросы ИИ по доступным файлам.</p>
        </article>
        <article>
          <Icon name="code" />
          <h3>Разработчик</h3>
          <p>Изменения кода, pull request, review и запуск CI.</p>
        </article>
        <article>
          <Icon name="settings" />
          <h3>Администратор проекта</h3>
          <p>Права разработчика и управление доступом к проекту.</p>
        </article>
      </div>
      <div className="filter-bar" aria-label="Раздел управления пользователями">
        {user.is_admin && (
          <button
            className={tab === "accounts" ? "filter selected" : "filter"}
            aria-pressed={tab === "accounts"}
            onClick={() => setTab("accounts")}
          >
            Учётные записи
          </button>
        )}
        <button
          className={tab === "access" ? "filter selected" : "filter"}
          aria-pressed={tab === "access"}
          onClick={() => setTab("access")}
        >
          Доступ к проектам
        </button>
      </div>
      {tab === "accounts" && user.is_admin ? (
        <Accounts user={user} />
      ) : (
        <ProjectAccess user={user} repos={repos} />
      )}
      <p className="small muted">
        Администратор платформы управляет аккаунтами и имеет административный
        доступ ко всей Gitea. Роль участника сама по себе не открывает проекты.{" "}
        {safeLink(settings.gitea_url) && (
          <a className="text-link" href={safeLink(settings.gitea_url)}>
            Команды и организации в Gitea
          </a>
        )}
      </p>
    </>
  );
}

function Accounts({ user }: { user: User }) {
  const [data, setData] = useState<Page<Account>>({
    items: [],
    page: 1,
    has_more: false,
  });
  const [page, setPage] = useState(1),
    [query, setQuery] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState("");
  const [create, setCreate] = useState(false),
    [editing, setEditing] = useState<Account | null>(null),
    [audit, setAudit] = useState<
      { id: number; action: string; detail: string; created_at: string }[]
    >([]);
  const generation = useRef(0);
  async function load() {
    const gen = ++generation.current;
    setBusy(true);
    setError("");
    try {
      const [users, events] = await Promise.all([
        api<Page<Account>>(`/admin/users?page=${page}`),
        api<typeof audit>("/admin/user-audit"),
      ]);
      if (gen === generation.current) {
        setData(users);
        setAudit(events);
      }
    } catch (e) {
      if (gen === generation.current)
        setError(
          errorText(e) +
            " Для управления аккаунтами нужен токен Gitea с правами read:admin и write:admin.",
        );
    } finally {
      if (gen === generation.current) setBusy(false);
    }
  }
  useEffect(() => {
    void load();
    return () => {
      generation.current++;
    };
  }, [page]);
  return (
    <>
      <div className="section-heading">
        <h2>Учётные записи</h2>
        <button
          className="primary"
          onClick={() => {
            setCreate(true);
            setEditing(null);
            setMessage("");
          }}
        >
          <Icon name="plus" size={17} />
          Добавить пользователя
        </button>
      </div>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="notice">
          {message}
        </div>
      )}
      {create && (
        <CreateAccount
          close={() => setCreate(false)}
          created={async () => {
            setCreate(false);
            setMessage(
              "Пользователь создан. Передайте временный пароль лично: при первом входе в Gitea его потребуется сменить. Письмо не отправлялось.",
            );
            await load();
          }}
        />
      )}
      {editing && (
        <EditAccount
          account={editing}
          self={editing.id === user.id}
          close={() => setEditing(null)}
          saved={async () => {
            setEditing(null);
            setMessage(
              "Права сохранены. Активные сессии пользователя завершены.",
            );
            await load();
          }}
        />
      )}
      <section className="panel">
        <label className="search-field">
          <Icon name="search" size={18} />
          <input
            aria-label="Поиск пользователей на странице"
            placeholder="Логин, имя или email…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        {busy ? (
          <p role="status" className="small muted">
            Загрузка пользователей…
          </p>
        ) : (
          <div className="table-wrap">
            <table className="people-table">
              <thead>
                <tr>
                  <th>Пользователь</th>
                  <th>Роль платформы</th>
                  <th>Статус</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                {data.items
                  .filter((x) =>
                    `${x.login} ${x.full_name} ${x.email}`
                      .toLowerCase()
                      .includes(query.toLowerCase()),
                  )
                  .map((x) => (
                    <tr key={x.id}>
                      <td>
                        <div className="person">
                          <span className="avatar">
                            {(x.full_name || x.login)[0].toUpperCase()}
                          </span>
                          <div>
                            <strong>
                              {x.full_name || x.login}
                              {x.id === user.id ? " · вы" : ""}
                            </strong>
                            <small>@{x.login}</small>
                            <small>{x.email}</small>
                          </div>
                        </div>
                      </td>
                      <td data-label="Роль платформы">
                        {x.role === "admin" ? "Администратор" : "Участник"}
                      </td>
                      <td data-label="Статус">
                        <span
                          className={`badge ${x.enabled ? "succeeded" : "cancelled"}`}
                        >
                          {x.enabled ? "Активен" : "Заблокирован"}
                        </span>
                      </td>
                      <td>
                        <button
                          className="secondary"
                          onClick={() => {
                            setEditing({ ...x });
                            setCreate(false);
                            setMessage("");
                          }}
                        >
                          Изменить
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {!data.items.some((x) =>
              `${x.login} ${x.full_name} ${x.email}`
                .toLowerCase()
                .includes(query.toLowerCase()),
            ) && <p className="empty">Пользователи не найдены.</p>}
          </div>
        )}
        <Pagination
          page={page}
          more={data.has_more}
          busy={busy}
          change={setPage}
        />
      </section>
      <details className="panel">
        <summary>Журнал изменений пользователей и прав</summary>
        <ul className="audit">
          {audit.map((x) => (
            <li key={x.id}>
              <strong>{x.detail}</strong>
              <small className="muted">
                {" "}
                · {x.action} · {new Date(x.created_at).toLocaleString("ru-RU")}
              </small>
            </li>
          ))}
        </ul>
        {!audit.length && <p className="muted">Изменений пока нет.</p>}
      </details>
    </>
  );
}

function CreateAccount({
  close,
  created,
}: {
  close: () => void;
  created: () => Promise<void>;
}) {
  const [login, setLogin] = useState(""),
    [name, setName] = useState(""),
    [email, setEmail] = useState(""),
    [password, setPassword] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/admin/users", {
        method: "POST",
        body: JSON.stringify({
          username: login,
          full_name: name,
          email,
          password,
        }),
      });
      setPassword("");
      await created();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="panel user-form" onSubmit={submit}>
      <h2>Новый пользователь</h2>
      <p>
        Будет создан аккаунт Gitea с ролью участника. Доступ к проектам
        назначается отдельно.
      </p>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      <div className="user-form-grid">
        <label>
          Логин
          <input
            autoComplete="off"
            required
            pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]{0,38}"
            value={login}
            onChange={(e) => setLogin(e.target.value)}
          />
        </label>
        <label>
          Имя
          <input
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Email
          <input
            type="email"
            autoComplete="off"
            required
            maxLength={254}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label>
          Временный пароль
          <input
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            maxLength={128}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <small className="muted">
            Не менее 12 символов. Пароль нужно сменить при первом входе.
          </small>
        </label>
      </div>
      <div className="form-actions">
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={close}
        >
          Отмена
        </button>
        <button className="primary" disabled={busy}>
          {busy ? "Создание…" : "Создать пользователя"}
        </button>
      </div>
    </form>
  );
}

function EditAccount({
  account,
  self,
  close,
  saved,
}: {
  account: Account;
  self: boolean;
  close: () => void;
  saved: () => Promise<void>;
}) {
  const [role, setRole] = useState(account.role),
    [enabled, setEnabled] = useState(account.enabled),
    [name, setName] = useState(account.full_name || ""),
    [confirmed, setConfirmed] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    setRole(account.role);
    setEnabled(account.enabled);
    setName(account.full_name || "");
    setConfirmed(false);
    setError("");
  }, [account]);
  const sensitive = role !== account.role || enabled !== account.enabled;
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(`/admin/users/${encodeURIComponent(account.login)}`, {
        method: "PATCH",
        body: JSON.stringify({ role, enabled, full_name: name }),
      });
      await saved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="panel user-form" onSubmit={submit}>
      <h2>@{account.login}</h2>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      <div className="user-form-grid">
        <label>
          Имя
          <input
            value={name}
            maxLength={100}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Роль платформы
          <select
            aria-label="Роль платформы"
            disabled={self}
            value={role}
            onChange={(e) => {
              setRole(e.target.value as Account["role"]);
              setConfirmed(false);
            }}
          >
            <option value="member">Участник</option>
            <option value="admin">Администратор платформы</option>
          </select>
        </label>
        <label>
          Статус аккаунта
          <select
            aria-label="Статус аккаунта"
            disabled={self}
            value={enabled ? "active" : "blocked"}
            onChange={(e) => {
              setEnabled(e.target.value === "active");
              setConfirmed(false);
            }}
          >
            <option value="active">Активен</option>
            <option value="blocked">Заблокирован</option>
          </select>
        </label>
      </div>
      {self && (
        <p className="small muted">
          Собственный административный доступ защищён от отключения.
        </p>
      )}
      {sensitive && (
        <label className="confirm-row">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          <span>
            Подтверждаю изменение доступа.{" "}
            {role === "admin"
              ? "Администратор получит управление всей платформой и приватными проектами."
              : !enabled
                ? "Пользователь потеряет доступ ко входу, задачам и Git."
                : "Пользователь сохранит только назначенные права проектов."}
          </span>
        </label>
      )}
      <div className="form-actions">
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={close}
        >
          Отмена
        </button>
        <button
          className="primary"
          disabled={busy || (sensitive && !confirmed)}
        >
          {busy ? "Сохранение…" : "Сохранить пользователя"}
        </button>
      </div>
    </form>
  );
}

function ProjectAccess({ user, repos }: { user: User; repos: Repo[] }) {
  const available = repos.filter((r) => r.permissions?.admin);
  const [repo, setRepo] = useState(available[0]?.full_name || ""),
    [page, setPage] = useState(1),
    [data, setData] = useState<Page<Member>>({
      items: [],
      page: 1,
      has_more: false,
    });
  const [login, setLogin] = useState(""),
    [role, setRole] = useState("read"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [removing, setRemoving] = useState("");
  const gen = useRef(0);
  const base = `/repos/${repo.split("/").map(encodeURIComponent).join("/")}/members`;
  async function load() {
    if (!repo) return;
    const current = ++gen.current;
    setBusy(true);
    setError("");
    try {
      const result = await api<Page<Member>>(`${base}?page=${page}`);
      if (current === gen.current) setData(result);
    } catch (e) {
      if (current === gen.current) setError(errorText(e));
    } finally {
      if (current === gen.current) setBusy(false);
    }
  }
  useEffect(() => {
    setData({ items: [], has_more: false, page });
    setLogin("");
    setRole("read");
    setRemoving("");
    setMessage("");
    void load();
    return () => {
      gen.current++;
    };
  }, [repo, page]);
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api<{ effective_permission: string }>(
        `${base}/${encodeURIComponent(login)}`,
        { method: "PUT", body: JSON.stringify({ role }) },
      );
      setMessage(
        `Доступ @${login} сохранён. Действующая роль: ${roleNames[result.effective_permission] || result.effective_permission}.`,
      );
      setLogin("");
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    setBusy(true);
    setError("");
    try {
      await api(`${base}/${encodeURIComponent(removing)}`, {
        method: "DELETE",
      });
      setMessage(
        `Прямой доступ @${removing} удалён. Права через команды и организации могут сохраняться.`,
      );
      setRemoving("");
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  if (!available.length)
    return (
      <div className="empty">
        <Icon name="lock" size={32} />
        <h2>Нет проектов с правами администратора</h2>
        <p>
          Управление участниками доступно владельцу или администратору проекта.
          Попросите владельца назначить нужную роль.
        </p>
      </div>
    );
  return (
    <section className="panel user-form">
      <label>
        Проект
        <select
          aria-label="Проект для управления доступом"
          disabled={busy}
          value={repo}
          onChange={(e) => {
            setRepo(e.target.value);
            setPage(1);
          }}
        >
          {available.map((r) => (
            <option key={r.id}>{r.full_name}</option>
          ))}
        </select>
      </label>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="notice">
          {message}
        </div>
      )}
      <p className="small muted">
        Владелец: {data.owner || "…"}. {data.note}
      </p>
      <form className="member-grant" onSubmit={save}>
        <label>
          Логин участника
          <input
            aria-label="Логин участника"
            required
            value={login}
            onChange={(e) => setLogin(e.target.value)}
            placeholder="Например, anna"
          />
        </label>
        <label>
          Роль в проекте
          <select
            aria-label="Роль в проекте"
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="read">Читатель</option>
            <option value="write">Разработчик</option>
            <option value="admin">Администратор проекта</option>
          </select>
        </label>
        <button
          className="primary"
          disabled={busy || !login.trim() || login === user.login}
        >
          Сохранить доступ
        </button>
      </form>
      {removing && (
        <div className="notice">
          <p>Удалить прямой доступ @{removing} к этому проекту?</p>
          <div className="form-actions">
            <button
              className="secondary"
              disabled={busy}
              onClick={() => setRemoving("")}
            >
              Отмена
            </button>
            <button
              className="danger"
              disabled={busy}
              onClick={() => void remove()}
            >
              Удалить доступ
            </button>
          </div>
        </div>
      )}
      {busy ? (
        <p role="status">Загрузка…</p>
      ) : (
        <div className="table-wrap">
          <table className="people-table">
            <thead>
              <tr>
                <th>Участник</th>
                <th>Действующая роль</th>
                <th>Действия</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((x) => (
                <tr key={x.id}>
                  <td>
                    <strong>{x.full_name || x.login}</strong>
                    <small>@{x.login}</small>
                  </td>
                  <td data-label="Роль проекта">
                    {roleNames[x.permission] || x.permission}
                  </td>
                  <td>
                    {x.protected ? (
                      <span className="small muted">Защищённый доступ</span>
                    ) : (
                      <div className="form-actions">
                        <button
                          className="secondary"
                          onClick={() => {
                            setLogin(x.login);
                            setRole(
                              ["read", "write", "admin"].includes(x.permission)
                                ? x.permission
                                : "read",
                            );
                          }}
                        >
                          Изменить роль
                        </button>
                        <button
                          className="text-link"
                          onClick={() => setRemoving(x.login)}
                        >
                          Удалить
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.items.length && (
            <p className="muted">
              Прямые участники пока не назначены. Владение проектом и командные
              права управляются в Gitea.
            </p>
          )}
        </div>
      )}
      <Pagination
        page={page}
        more={data.has_more}
        busy={busy}
        change={setPage}
      />
    </section>
  );
}

function Pagination({
  page,
  more,
  busy,
  change,
}: {
  page: number;
  more: boolean;
  busy: boolean;
  change: (value: number) => void;
}) {
  return (
    <div className="pagination">
      <button
        className="secondary"
        disabled={busy || page === 1}
        onClick={() => change(page - 1)}
      >
        Назад
      </button>
      <span className="small muted">Страница {page}</span>
      <button
        className="secondary"
        disabled={busy || !more}
        onClick={() => change(page + 1)}
      >
        Далее
      </button>
    </div>
  );
}
