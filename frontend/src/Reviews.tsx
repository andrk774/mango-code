import { useEffect, useRef, useState } from "react";
import { api, safeLink } from "./api";
import { Icon } from "./Icon";
import { DiffView, State } from "./Workbench";
import type { Repo } from "./types";

export type Pull = {
  number: number;
  title: string;
  state: string;
  html_url: string;
  body: string;
  head: { sha: string; ref: string; repo?: { id: number } };
  base: { ref: string; repo?: { id: number } };
  user?: { login: string };
  merged?: boolean;
};
type Review = {
  id: number;
  body: string;
  state: string;
  commit_id?: string;
  user?: { login: string };
  submitted_at?: string;
  created_at?: string;
};
type Collaboration = {
  warnings?: string[];
  sha: string;
  reviews: Review[];
  comments: Review[];
  checks: {
    state: string;
    statuses: {
      id: number;
      context: string;
      state: string;
      description: string;
      target_url?: string;
    }[];
  };
  truncated: boolean;
};

// PRs form a stack only when one targets the other's branch in the same repo.
export function linkedPulls(pull: Pull, all: Pull[]) {
  return all.filter(
    (p) =>
      p.number !== pull.number &&
      p.state === "open" &&
      ((p.head.ref === pull.base.ref &&
        p.head.repo?.id != null &&
        p.head.repo.id === pull.base.repo?.id) ||
        (p.base.ref === pull.head.ref &&
          p.base.repo?.id != null &&
          p.base.repo.id === pull.head.repo?.id)),
  );
}

export function PullReview({
  repo,
  number,
  all,
  onSelect,
  onTask,
}: {
  repo: Repo;
  number: number;
  all: Pull[];
  onSelect: (n: number) => void;
  onTask?: (kind: string, repo: string, pr: number) => void;
}) {
  const [detail, setDetail] = useState<{
    pull: Pull;
    diff: string;
    sha: string;
  } | null>(null);
  const [collaboration, setCollaboration] = useState<Collaboration | null>(
    null,
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState("overview");
  const [event, setEvent] = useState("COMMENT");
  const [body, setBody] = useState("");
  const epoch = useRef(0);
  const draft = useRef(new Map<string, string>());
  const key = repo.full_name + "#" + number;
  const encoded = repo.full_name.split("/").map(encodeURIComponent).join("/");
  const prefix = "/workbench/repos/" + encoded + "/pulls/" + number;
  async function load() {
    const request = ++epoch.current;
    setLoading(true);
    setError("");
    setDetail(null);
    setCollaboration(null);
    try {
      const [d, c] = await Promise.all([
        api<{ pull: Pull; diff: string; sha: string }>(
          "/forge/repos/" + encoded + "/pulls/" + number,
        ),
        api<Collaboration>(prefix),
      ]);
      if (request !== epoch.current) return;
      if (d.sha !== c.sha)
        throw Error("PR изменился во время загрузки. Обновите его.");
      setDetail(d);
      setCollaboration(c);
    } catch (e) {
      if (request === epoch.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (request === epoch.current) setLoading(false);
    }
  }
  useEffect(() => {
    setBody(draft.current.get(key) || "");
    setEvent("COMMENT");
    void load();
    return () => {
      epoch.current++;
    };
  }, [key]);
  async function submit() {
    if (!detail) return;
    const request = epoch.current;
    setBusy(true);
    setError("");
    try {
      await api(prefix + "/reviews", {
        method: "POST",
        body: JSON.stringify({ expected_sha: detail.sha, event, body }),
      });
      draft.current.delete(key);
      if (request === epoch.current) {
        setBody("");
        await load();
      }
    } catch (e) {
      if (request === epoch.current)
        setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const related = detail ? linkedPulls(detail.pull, all) : [];
  const latestStatuses = Object.values(
    Object.fromEntries(
      [...(collaboration?.checks.statuses || [])]
        .sort((a, b) => a.id - b.id)
        .map((s) => [s.context, s]),
    ),
  );
  return (
    <div className="review-detail">
      <ErrorBox error={error} />
      {loading && <p role="status">Загружаем PR, обсуждение и проверки…</p>}
      {detail && collaboration && (
        <>
          {collaboration.warnings?.map((message) => (
            <div className="notice" key={message}>
              {message}
            </div>
          ))}
          <div className="review-title">
            <div>
              <span
                className={
                  "pull-state " +
                  (detail.pull.merged ? "merged" : detail.pull.state)
                }
              >
                {detail.pull.merged
                  ? "Merged"
                  : detail.pull.state === "open"
                    ? "Open"
                    : "Closed"}
              </span>
              <h2>
                {detail.pull.title} <span className="muted">#{number}</span>
              </h2>
              <p>
                <code>{detail.pull.head.ref}</code>
                <span> → </span>
                <code>{detail.pull.base.ref}</code> ·{" "}
                <code>{detail.sha.slice(0, 10)}</code>
              </p>
            </div>
            <button
              className="secondary"
              disabled={busy || loading}
              onClick={() => void load()}
            >
              Обновить
            </button>
          </div>
          <div className="filter-bar">
            {[
              ["overview", "Обсуждение"],
              ["changes", "Изменения"],
              ["checks", "Проверки"],
            ].map(([k, l]) => (
              <button
                key={k}
                className={"filter " + (tab === k ? "selected" : "")}
                aria-pressed={tab === k}
                onClick={() => setTab(k)}
              >
                {l}
              </button>
            ))}
          </div>
          {tab === "changes" ? (
            <DiffView diff={detail.diff} />
          ) : tab === "checks" ? (
            <div className="panel">
              <h3>Проверки commit {detail.sha.slice(0, 8)}</h3>
              {latestStatuses.length ? (
                latestStatuses.map((s) => (
                  <div className="status-row" key={s.context}>
                    <Icon name={s.state === "success" ? "check" : "checks"} />
                    <div>
                      <strong>{s.context}</strong>
                      <p>{s.description}</p>
                    </div>
                    <State value={s.state} />
                    {safeLink(s.target_url) && (
                      <a className="text-link" href={safeLink(s.target_url)}>
                        Подробнее ↗
                      </a>
                    )}
                  </div>
                ))
              ) : (
                <div className="empty">
                  <h3>Нет опубликованных проверок</h3>
                  <p>Успешный CI для этого commit не подтверждён.</p>
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="panel pr-description">
                <h3>Описание изменения</h3>
                <div className="answer-text">
                  {detail.pull.body || "Описание пока не добавлено."}
                </div>
              </div>
              <div className="review-timeline">
                {[
                  ...collaboration.comments.map((c) => ({
                    ...c,
                    kind: "comment",
                  })),
                  ...collaboration.reviews.map((c) => ({
                    ...c,
                    kind: "review",
                  })),
                ]
                  .sort(
                    (a, b) =>
                      new Date(a.created_at || a.submitted_at || 0).getTime() -
                      new Date(b.created_at || b.submitted_at || 0).getTime(),
                  )
                  .map((c, i) => (
                    <article
                      className="review-comment"
                      key={c.kind + "-" + c.id + "-" + i}
                    >
                      <header>
                        <span className="avatar">
                          {c.user?.login?.[0]?.toUpperCase() || "M"}
                        </span>
                        <strong>{c.user?.login || "Участник"}</strong>
                        <span>
                          {(
                            {
                              APPROVED: "Одобрено",
                              APPROVE: "Одобрено",
                              REQUEST_CHANGES: "Нужны изменения",
                              REQUESTED_CHANGES: "Нужны изменения",
                              COMMENT: "Комментарий",
                              COMMENTED: "Комментарий",
                            } as Record<string, string>
                          )[c.state] || "Комментарий"}
                        </span>
                      </header>
                      <div className="answer-text">
                        {c.body || "Без комментария"}
                      </div>
                      {c.commit_id && c.commit_id !== detail.sha && (
                        <small className="notice">
                          Ревью предыдущей версии {c.commit_id.slice(0, 8)}
                        </small>
                      )}
                    </article>
                  ))}
              </div>
              {!collaboration.reviews.length &&
                !collaboration.comments.length && (
                  <p className="empty-inline">
                    Обсуждение ещё не началось. Добавьте первое ревью.
                  </p>
                )}
            </>
          )}
          {collaboration.truncated && (
            <p className="notice">
              Показана первая страница обсуждения и проверок. Полная история
              доступна в Gitea.
            </p>
          )}
          <div className="review-bottom">
            <section className="panel stack-panel">
              <span className="eyebrow">СВЯЗАННЫЕ PULL REQUESTS</span>
              <h3>Цепочка изменений</h3>
              <div className="stack-current">
                <Icon name="branch" />#{number} · {detail.pull.head.ref}
              </div>
              {related.map((p) => (
                <button
                  className="stack-item"
                  key={p.number}
                  onClick={() => onSelect(p.number)}
                >
                  <Icon name="branch" size={16} />
                  <span>
                    #{p.number} {p.title}
                    <small>
                      {p.head.ref} → {p.base.ref}
                    </small>
                  </span>
                  <span>↗</span>
                </button>
              ))}
              {!related.length && (
                <p className="muted">
                  Связанных открытых PR на этой странице нет.
                </p>
              )}
              <p className="small muted">
                Связи определяются по исходной и целевой веткам одного
                репозитория. Merge каждого PR выполняется с правилами защиты
                ветки.
              </p>
              <a className="text-link" href={safeLink(detail.pull.html_url)}>
                Открыть в Gitea ↗
              </a>
            </section>
            {repo.permissions?.push && detail.pull.state === "open" && (
              <form
                className="panel review-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void submit();
                }}
              >
                <h3>Ваше ревью</h3>
                <label>
                  Решение
                  <select
                    aria-label="Решение ревью"
                    disabled={busy}
                    value={event}
                    onChange={(e) => setEvent(e.target.value)}
                  >
                    <option value="COMMENT">Комментарий</option>
                    <option value="APPROVE">Одобрить</option>
                    <option value="REQUEST_CHANGES">Запросить изменения</option>
                  </select>
                </label>
                <textarea
                  aria-label="Текст ревью"
                  value={body}
                  maxLength={10000}
                  required
                  placeholder="Что стоит изменить или учесть?"
                  onChange={(e) => {
                    setBody(e.target.value);
                    draft.current.set(key, e.target.value);
                  }}
                />
                <div className="form-actions">
                  {onTask && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() => onTask("review", repo.full_name, number)}
                    >
                      <Icon name="spark" size={16} /> Попросить AI проверить
                    </button>
                  )}
                  <button className="primary" disabled={busy || !body.trim()}>
                    {busy ? "Отправка…" : "Отправить ревью"}
                  </button>
                </div>
                <small className="muted">
                  Ревью относится к {detail.sha.slice(0, 10)}. При изменении PR
                  потребуется обновить данные.
                </small>
              </form>
            )}
          </div>
        </>
      )}
    </div>
  );
}
function ErrorBox({ error }: { error: string }) {
  return error ? (
    <div role="alert" className="notice error">
      {error}
    </div>
  ) : null;
}

export function ReviewsCenter({
  repos,
  onTask,
}: {
  repos: Repo[];
  onTask: (kind: string, repo: string, pr: number) => void;
}) {
  const [name, setName] = useState(repos[0]?.full_name || "");
  useEffect(() => {
    if (!name && repos.length) setName(repos[0].full_name);
  }, [repos, name]);
  const [pulls, setPulls] = useState<Pull[]>([]);
  const [number, setNumber] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState("open");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const repo = repos.find((r) => r.full_name === name);
  useEffect(() => {
    let valid = true;
    setPulls([]);
    setNumber(null);
    setError("");
    if (name) {
      setLoading(true);
      api<Pull[]>(
        "/forge/repos/" +
          name.split("/").map(encodeURIComponent).join("/") +
          "/pulls?page=" +
          page,
      )
        .then((r) => {
          if (valid) setPulls(r);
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
    };
  }, [name, page]);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">COLLABORATE / REVIEW</span>
          <h1>Pull requests</h1>
          <p>Обсудите идею. Проверьте изменение. Двигайтесь дальше.</p>
        </div>
        <label className="repo-picker">
          <span className="sr-only">Репозиторий для ревью</span>
          <select
            aria-label="Репозиторий для ревью"
            value={name}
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
      <ErrorBox error={error} />
      {number && repo ? (
        <>
          <button
            className="text-link review-back"
            onClick={() => setNumber(null)}
          >
            ← К списку pull requests
          </button>
          <PullReview
            key={name}
            repo={repo}
            number={number}
            all={pulls}
            onSelect={setNumber}
            onTask={onTask}
          />
        </>
      ) : (
        <>
          <div className="filter-bar">
            {[
              ["open", "Открытые"],
              ["closed", "Закрытые"],
              ["all", "Все"],
            ].map(([k, l]) => (
              <button
                className={"filter " + (filter === k ? "selected" : "")}
                key={k}
                aria-pressed={filter === k}
                onClick={() => setFilter(k)}
              >
                {l}
              </button>
            ))}
          </div>
          <div className="pull-list">
            {pulls
              .filter((p) => filter === "all" || p.state === filter)
              .map((p) => (
                <button
                  className="pull-row"
                  key={p.number}
                  onClick={() => setNumber(p.number)}
                >
                  <Icon name="branch" />
                  <div>
                    <strong>{p.title}</strong>
                    <small>
                      #{p.number} · {p.head.ref} → {p.base.ref}
                    </small>
                  </div>
                  <span className="scope-pill">
                    {p.merged
                      ? "Merged"
                      : p.state === "open"
                        ? "Open"
                        : "Closed"}
                  </span>
                  <span>↗</span>
                </button>
              ))}
            {!pulls.filter((p) => filter === "all" || p.state === filter)
              .length && (
              <div className="empty grid-paper">
                <Icon name="branch" size={36} />
                <h2>
                  {loading
                    ? "Загружаем pull requests…"
                    : "Здесь пока нет изменений"}
                </h2>
                <p>
                  Создайте PR из репозитория или поручите AI подготовить
                  исправление.
                </p>
              </div>
            )}
          </div>
          <div className="pagination">
            <button
              className="secondary"
              disabled={page === 1 || loading}
              onClick={() => setPage((p) => p - 1)}
            >
              ← Назад
            </button>
            <span>Страница {page}</span>
            <button
              className="secondary"
              disabled={pulls.length < 30 || loading}
              onClick={() => setPage((p) => p + 1)}
            >
              Далее →
            </button>
          </div>
        </>
      )}
    </>
  );
}
