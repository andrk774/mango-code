import { useEffect, useRef, useState } from "react";
import { api, safeLink } from "./api";
import type { Repo } from "./types";
import { PullReview } from "./Reviews";
type Tree = { sha: string; tree: { path: string; type: string }[] };
type ImportJob = {
  id: string;
  name: string;
  state: "queued" | "running" | "succeeded" | "failed" | "uncertain";
  error?: string;
};
type Pull = {
  number: number;
  title: string;
  state: string;
  html_url: string;
  head: { sha: string; ref: string };
  base: { ref: string };
  body: string;
};
export function Repository({ repo, back }: { repo: Repo; back: () => void }) {
  const [ref, setRef] = useState(repo.default_branch),
    [tree, setTree] = useState<Tree | null>(null),
    [file, setFile] = useState<{ path: string; content: string } | null>(null),
    [filter, setFilter] = useState(""),
    [error, setError] = useState(""),
    [tab, setTab] = useState("code"),
    [pulls, setPulls] = useState<Pull[]>([]),
    [pull, setPull] = useState<{
      pull: Pull;
      diff: string;
      sha: string;
    } | null>(null),
    [busy, setBusy] = useState(false);
  const [title, setTitle] = useState(""),
    [head, setHead] = useState(""),
    [base, setBase] = useState(repo.default_branch);
  const fileRequest = useRef(0);
  const pullRequest = useRef(0);
  const prefix =
    "/forge/repos/" +
    repo.full_name.split("/").map(encodeURIComponent).join("/");
  useEffect(() => {
    let valid = true;
    setBusy(true);
    setError("");
    setFile(null);
    setTree(null);
    fileRequest.current++;
    api<Tree>(prefix + "/tree?ref=" + encodeURIComponent(ref))
      .then((t) => {
        if (valid) setTree(t);
      })
      .catch((e) => {
        if (valid) setError(e.message);
      })
      .finally(() => {
        if (valid) setBusy(false);
      });
    return () => {
      valid = false;
      fileRequest.current++;
      pullRequest.current++;
    };
  }, [prefix, ref]);
  async function loadPulls() {
    setTab("pulls");
    setError("");
    try {
      setPulls(await api<Pull[]>(prefix + "/pulls"));
    } catch (e) {
      setError(String(e));
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <button className="text-link" onClick={back}>
            Все проекты
          </button>
          <h1>{repo.full_name}</h1>
          <p>{repo.description || "Код и совместная разработка"}</p>
        </div>
        <a className="secondary" href={safeLink(repo.html_url)}>
          Открыть Gitea
        </a>
      </div>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      <div className="filter-bar">
        <button
          className={"filter " + (tab === "code" ? "selected" : "")}
          onClick={() => setTab("code")}
        >
          Код
        </button>
        <button
          className={"filter " + (tab === "pulls" ? "selected" : "")}
          onClick={() => void loadPulls()}
        >
          Pull requests
        </button>
      </div>
      {tab === "code" ? (
        <>
          <form
            className="forge-ref"
            onSubmit={(e) => {
              e.preventDefault();
              const value = new FormData(e.currentTarget).get("ref");
              setRef(String(value));
            }}
          >
            <label>
              Ветка или commit
              <input name="ref" defaultValue={ref} required />
            </label>
            <button className="secondary">Открыть версию</button>
          </form>
          {tree && (
            <p className="small muted">
              Зафиксированная версия: <code>{tree.sha}</code>
            </p>
          )}
          <div className="forge-browser">
            <section className="panel">
              <input
                aria-label="Поиск файлов"
                placeholder="Поиск по имени файла…"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              {busy ? (
                <p role="status">Загрузка дерева…</p>
              ) : (
                <div className="forge-files">
                  {tree?.tree
                    .filter(
                      (x) =>
                        x.type === "blob" &&
                        x.path.toLowerCase().includes(filter.toLowerCase()),
                    )
                    .map((x) => (
                      <button
                        key={x.path}
                        className={
                          file?.path === x.path ? "file selected" : "file"
                        }
                        onClick={async () => {
                          const request = ++fileRequest.current;
                          try {
                            setError("");
                            setFile(null);
                            const result = await api<{
                              path: string;
                              content: string;
                            }>(
                              prefix +
                                "/file?sha=" +
                                tree.sha +
                                "&path=" +
                                encodeURIComponent(x.path),
                            );
                            if (request === fileRequest.current)
                              setFile(result);
                          } catch (e) {
                            if (request === fileRequest.current)
                              setError(String(e));
                          }
                        }}
                      >
                        {x.path}
                      </button>
                    ))}
                </div>
              )}
            </section>
            <section className="panel forge-source">
              {file ? (
                <>
                  <h2>{file.path}</h2>
                  <pre>
                    {file.content.split("\n").map((line, i) => (
                      <div key={i} id={"L" + (i + 1)}>
                        <span className="line-number">{i + 1}</span>
                        {line || " "}
                      </div>
                    ))}
                  </pre>
                </>
              ) : (
                <div className="empty">
                  <h2>Выберите файл</h2>
                  <p>Содержимое открывается на зафиксированном commit SHA.</p>
                </div>
              )}
            </section>
          </div>
        </>
      ) : (
        <>
          <section className="panel">
            {pulls.length ? (
              pulls.map((p) => (
                <button
                  className="task-row"
                  key={p.number}
                  onClick={async () => {
                    const request = ++pullRequest.current;
                    setPull(null);
                    try {
                      const result = await api<{
                        pull: Pull;
                        diff: string;
                        sha: string;
                      }>(prefix + "/pulls/" + p.number);
                      if (request === pullRequest.current) setPull(result);
                    } catch (e) {
                      setError(String(e));
                    }
                  }}
                >
                  <strong>
                    #{p.number} {p.title}
                  </strong>
                  <span>{p.state}</span>
                </button>
              ))
            ) : (
              <p>Pull request пока нет.</p>
            )}
          </section>
          {pull && (
            <PullReview
              repo={repo}
              number={pull.pull.number}
              all={pulls}
              onSelect={async (number) => {
                const request = ++pullRequest.current;
                try {
                  const result = await api<{
                    pull: Pull;
                    diff: string;
                    sha: string;
                  }>(prefix + "/pulls/" + number);
                  if (request === pullRequest.current) setPull(result);
                } catch (e) {
                  if (request === pullRequest.current) setError(String(e));
                }
              }}
            />
          )}
          {repo.permissions?.push && (
            <form
              className="panel user-form"
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await api(prefix + "/pulls", {
                    method: "POST",
                    body: JSON.stringify({ title, head, base, body: "" }),
                  });
                  setTitle("");
                  await loadPulls();
                } catch (e) {
                  setError(String(e));
                }
              }}
            >
              <h2>Создать pull request</h2>
              <label>
                Название
                <input
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              <label>
                Ветка изменений
                <input
                  required
                  value={head}
                  onChange={(e) => setHead(e.target.value)}
                />
              </label>
              <label>
                Целевая ветка
                <input
                  required
                  value={base}
                  onChange={(e) => setBase(e.target.value)}
                />
              </label>
              <button className="primary">Создать pull request</button>
            </form>
          )}
        </>
      )}
    </>
  );
}
export function CreateRepository({
  done,
  cancel,
}: {
  done: () => void;
  cancel: () => void;
}) {
  const [name, setName] = useState(""),
    [source, setSource] = useState(""),
    [mirror, setMirror] = useState(true),
    [requireCI, setRequireCI] = useState(true),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [job, setJob] = useState<ImportJob | null>(null);
  const completed = useRef(done);
  completed.current = done;
  useEffect(() => {
    let active = true;
    api<ImportJob[]>("/forge/imports")
      .then((rows) => {
        if (active && Array.isArray(rows))
          setJob(
            (current) =>
              current || rows.find((row) => row.state !== "succeeded") || null,
          );
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.state)) return;
    let active = true;
    const timer = window.setInterval(() => {
      api<ImportJob>("/forge/imports/" + job.id)
        .then((next) => {
          if (!active) return;
          setJob(next);
          if (next.state === "succeeded") completed.current();
        })
        .catch((e) => {
          if (active) setError(String(e));
        });
    }, 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [job?.id, job?.state]);
  async function checkImport(action: "reconcile" | "retry") {
    if (!job) return;
    setBusy(true);
    setError("");
    try {
      const next = await api<ImportJob>(
        "/forge/imports/" + job.id + "/" + action,
        { method: "POST" },
      );
      setJob(next);
      if (next.state === "succeeded") done();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      className="panel user-form"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          const result = await api<ImportJob>(
            source ? "/forge/imports" : "/forge/repos",
            {
              method: "POST",
              body: JSON.stringify(
                source
                  ? { name, source, mirror, require_ci: requireCI }
                  : { name, require_ci: requireCI },
              ),
            },
          );
          if (source && result.state !== "succeeded") setJob(result);
          else done();
        } catch (e) {
          setError(String(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <h2>Новый репозиторий</h2>
      {job && (
        <div className="notice" role="status">
          <strong>
            Импорт {job.name}:{" "}
            {
              {
                queued: "в очереди",
                running: "выполняется",
                succeeded: "готов",
                failed: "ошибка",
                uncertain: "нужна проверка результата",
              }[job.state]
            }
          </strong>
          <p>
            {job.error ||
              "Можно закрыть эту форму: импорт продолжится. Статус будет доступен при следующем открытии."}
          </p>
          {["failed", "uncertain"].includes(job.state) && (
            <button
              type="button"
              disabled={busy}
              onClick={() => checkImport("reconcile")}
            >
              Проверить результат
            </button>
          )}
          {job.state === "failed" && (
            <button
              type="button"
              disabled={busy}
              onClick={() => checkImport("retry")}
            >
              Повторить после ошибки
            </button>
          )}
        </div>
      )}
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      <label>
        Название
        <input
          required
          pattern="[A-Za-z0-9][A-Za-z0-9_-]{0,80}"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <label>
        Импорт из GitHub (необязательно)
        <input
          type="url"
          placeholder="https://github.com/owner/repository"
          value={source}
          onChange={(e) => setSource(e.target.value)}
        />
      </label>
      {source && (
        <label>
          Режим
          <select
            value={mirror ? "mirror" : "import"}
            onChange={(e) => setMirror(e.target.value === "mirror")}
          >
            <option value="mirror">
              Одностороннее зеркало: основной источник GitHub
            </option>
            <option value="import">
              Однократный импорт: основной источник Mango Code
            </option>
          </select>
        </label>
      )}
      {(!source || !mirror) && (
        <label>
          <input
            type="checkbox"
            checked={requireCI}
            onChange={(e) => setRequireCI(e.target.checked)}
          />
          Защитить main: один approve и успешная проверка mango/ci перед merge
          <p className="small muted">
            Проверка запускается задачей CI. До её успешного завершения merge
            будет заблокирован.
          </p>
        </label>
      )}
      <p className="small muted">
        Репозиторий будет приватным. Импортируется только Git-история публичного
        репозитория; issues, PR и CI не переносятся. Для создания нужен scope
        write:user.
      </p>
      <div className="form-actions">
        <button type="button" className="secondary" onClick={cancel}>
          Отмена
        </button>
        <button className="primary" disabled={busy}>
          {busy ? "Создание…" : "Создать репозиторий"}
        </button>
      </div>
    </form>
  );
}
