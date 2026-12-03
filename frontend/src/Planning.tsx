import { useEffect, useRef, useState } from "react";
import { api, safeLink } from "./api";
import { Icon } from "./Icon";
import type { Repo } from "./types";

type Issue = {
  id: number;
  number: number;
  title: string;
  body: string;
  state: string;
  html_url: string;
  user?: { login: string };
  labels?: { id: number; name: string }[];
  created_at: string;
};
export function Planning({
  repos,
  onPlan,
}: {
  repos: Repo[];
  onPlan: (repo: string, prompt: string) => void;
}) {
  const [name, setName] = useState(repos[0]?.full_name || "");
  useEffect(() => {
    if (!name && repos.length) setName(repos[0].full_name);
  }, [repos, name]);
  const [state, setState] = useState("open");
  const [page, setPage] = useState(1);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [selected, setSelected] = useState<Issue | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const epoch = useRef(0);
  const repo = repos.find((r) => r.full_name === name);
  const prefix =
    "/workbench/repos/" +
    name.split("/").map(encodeURIComponent).join("/") +
    "/issues";
  async function load() {
    const request = ++epoch.current;
    setError("");
    try {
      const rows = await api<Issue[]>(
        prefix + "?state=" + state + "&page=" + page,
      );
      if (request === epoch.current) setIssues(rows);
    } catch (e) {
      if (request === epoch.current)
        setError(e instanceof Error ? e.message : String(e));
    }
  }
  useEffect(() => {
    setIssues([]);
    setSelected(null);
    setCreating(false);
    setTitle("");
    setBody("");
    if (name) void load();
    return () => {
      epoch.current++;
    };
  }, [name, state, page]);
  async function create() {
    const request = epoch.current;
    setBusy(true);
    setError("");
    try {
      const issue = await api<Issue>(prefix, {
        method: "POST",
        body: JSON.stringify({ title, body }),
      });
      if (request === epoch.current) {
        setCreating(false);
        setTitle("");
        setBody("");
        await load();
        setSelected(issue);
      }
    } catch (e) {
      if (request === epoch.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  async function toggle() {
    if (!selected) return;
    const request = epoch.current;
    setBusy(true);
    setError("");
    try {
      const next = await api<Issue>(prefix + "/" + selected.number, {
        method: "PATCH",
        body: JSON.stringify({
          state: selected.state === "open" ? "closed" : "open",
        }),
      });
      if (request === epoch.current) {
        await load();
        setSelected(next);
      }
    } catch (e) {
      if (request === epoch.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">PLAN / BUILD WITH INTENT</span>
          <h1>Планирование</h1>
          <p>Превратите идею в понятную задачу для команды и AI.</p>
        </div>
        <label className="repo-picker">
          <span className="sr-only">Репозиторий для планирования</span>
          <select
            aria-label="Репозиторий для планирования"
            value={name}
            disabled={busy}
            onChange={(e) => {
              setName(e.target.value);
              setPage(1);
            }}
          >
            {repos.map((r) => (
              <option key={r.id}>{r.full_name}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="planning-toolbar">
        <div className="filter-bar">
          {[
            ["open", "Открытые"],
            ["closed", "Закрытые"],
            ["all", "Все"],
          ].map(([k, v]) => (
            <button
              key={k}
              className={"filter " + (state === k ? "selected" : "")}
              aria-pressed={state === k}
              disabled={busy}
              onClick={() => {
                setState(k);
                setPage(1);
              }}
            >
              {v}
            </button>
          ))}
        </div>
        {repo?.permissions?.push && (
          <button
            className="primary"
            disabled={busy}
            onClick={() => {
              setCreating(!creating);
              setSelected(null);
            }}
          >
            Новая issue +
          </button>
        )}
      </div>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {creating && (
        <form
          className="panel issue-form"
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <h2>Что нужно сделать?</h2>
          <label>
            Название issue
            <input
              aria-label="Название issue"
              required
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label>
            Описание и критерии
            <textarea
              aria-label="Описание issue"
              maxLength={10000}
              value={body}
              placeholder="Контекст, ожидаемый результат и способ проверки…"
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          <div className="form-actions">
            <button
              className="secondary"
              type="button"
              onClick={() => setCreating(false)}
            >
              Отмена
            </button>
            <button className="primary" disabled={busy || !title.trim()}>
              {busy ? "Создание…" : "Создать issue"}
            </button>
          </div>
        </form>
      )}
      <div className={"planning-grid " + (selected ? "with-detail" : "")}>
        <div className="pull-list">
          {issues.map((issue) => (
            <button
              key={issue.id}
              className="pull-row"
              onClick={() => setSelected(issue)}
            >
              <Icon name={issue.state === "closed" ? "check" : "issues"} />
              <div>
                <strong>{issue.title}</strong>
                <small>
                  #{issue.number} · {issue.user?.login} ·{" "}
                  {new Date(issue.created_at).toLocaleDateString("ru-RU")}
                </small>
              </div>
              <span>↗</span>
            </button>
          ))}
          {!issues.length && (
            <div className="empty grid-paper">
              <Icon name="issues" size={38} />
              <h2>Пока нет issues</h2>
              <p>Опишите задачу, ожидаемый результат и критерии проверки.</p>
            </div>
          )}
        </div>
        {selected && (
          <article className="panel issue-detail">
            <div className="section-heading">
              <span className={"pull-state " + selected.state}>
                {selected.state === "open" ? "Open" : "Closed"} · #
                {selected.number}
              </span>
              <button
                className="icon-button"
                aria-label="Закрыть просмотр issue"
                onClick={() => setSelected(null)}
              >
                ×
              </button>
            </div>
            <h2>{selected.title}</h2>
            <div className="answer-text">
              {selected.body || "Описание отсутствует"}
            </div>
            <div className="issue-labels">
              {selected.labels?.map((l) => (
                <span className="scope-pill" key={l.id}>
                  {l.name}
                </span>
              ))}
            </div>
            <div className="form-actions">
              <button
                className="primary"
                onClick={() =>
                  onPlan(
                    name,
                    `Составь план выполнения issue #${selected.number}: ${selected.title}\n\n${selected.body}\n\nУкажи этапы, затрагиваемые файлы, риски и проверки. Пока не изменяй код.`,
                  )
                }
              >
                <Icon name="spark" size={16} /> Составить план с AI
              </button>
              {repo?.permissions?.push && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => void toggle()}
                >
                  {selected.state === "open"
                    ? "Закрыть issue"
                    : "Открыть заново"}
                </button>
              )}
            </div>
            <a className="text-link" href={safeLink(selected.html_url)}>
              Обсуждение в Gitea ↗
            </a>
          </article>
        )}
      </div>
      <div className="pagination">
        <button
          className="secondary"
          disabled={page === 1 || busy}
          onClick={() => setPage((p) => p - 1)}
        >
          ← Назад
        </button>
        <span>Страница {page}</span>
        <button
          className="secondary"
          disabled={issues.length < 30 || busy}
          onClick={() => setPage((p) => p + 1)}
        >
          Далее →
        </button>
      </div>
    </>
  );
}
