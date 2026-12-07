import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { Repo } from "./types";
import "./diagram-canvas.js";
import "./collaboration.css";

type Diagram = { nodes: unknown[]; edges: unknown[] };
type Room = { id: string; title: string; code: string; language: string; diagram: Diagram; code_version: number; diagram_version: number; can_edit: boolean };
type Draft = { room: Room; code: string; language: string; diagram: Diagram; codeBase: number; diagramBase: number; codeDirty: boolean; diagramDirty: boolean };
type Canvas = HTMLElement & { value: Diagram; disabled: boolean };
const languages = ["python", "javascript", "typescript", "go", "java", "sql", "text"];
const equal = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const fresh = (room: Room): Draft => ({ room, code: room.code, language: room.language, diagram: room.diagram, codeBase: room.code_version, diagramBase: room.diagram_version, codeDirty: false, diagramDirty: false });

export function Collaboration({ repos, active }: { repos: Repo[]; active: boolean }) {
  const [repo, setRepo] = useState("");
  const [rooms, setRooms] = useState<{ id: string; title: string }[]>([]);
  const [roomID, setRoomID] = useState("");
  const [canCreate, setCanCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const cache = useRef(new Map<string, Draft>());
  const current = useRef(draft); current.current = draft;
  const selected = useRef(""); selected.current = repo + "/" + roomID;
  const holder = useRef<HTMLDivElement>(null);
  const canvas = useRef<Canvas | null>(null);
  const generation = useRef(0);
  const base = "/collaboration/" + repo.split("/").map(encodeURIComponent).join("/") + "/rooms";

  function update(next: Draft) {
    current.current = next; cache.current.set(selected.current, next); setDraft(next);
  }
  useEffect(() => {
    if (active && !repo && repos.length) setRepo(repos[0].full_name);
  }, [active, repo, repos]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if ([...cache.current.values()].some(d => d.codeDirty || d.diagramDirty)) { e.preventDefault(); e.returnValue = ""; }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  useEffect(() => {
    if (!active || !repo) return;
    let alive = true;
    api<{ items: typeof rooms; can_edit: boolean }>(base).then(r => {
      if (!alive) return;
      setRooms(r.items); setCanCreate(r.can_edit); setError("");
    }).catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [active, repo, base]);
  useEffect(() => {
    if (!active || !repo || !roomID) return;
    const epoch = ++generation.current;
    let canceled = false;
    let timer: ReturnType<typeof setTimeout>;
    const key = repo + "/" + roomID;
    setDraft(cache.current.get(key) || null);
    async function refresh() {
      try {
        let remote = await api<Room>(base + "/" + roomID);
        if (canceled || generation.current !== epoch) return;
        const prior = cache.current.get(key);
        // A poll started before a save can arrive after it. Never roll back
        // versions/content that this session has already saved successfully.
        if (prior) {
          if(remote.code_version < prior.room.code_version) remote={...remote,code:prior.room.code,language:prior.room.language,code_version:prior.room.code_version};
          if(remote.diagram_version < prior.room.diagram_version) remote={...remote,diagram:prior.room.diagram,diagram_version:prior.room.diagram_version};
        }
        const next = prior ? { ...prior, room: remote,
          ...(!prior.codeDirty ? { code: remote.code, language: remote.language, codeBase: remote.code_version } : {}),
          ...(!prior.diagramDirty ? { diagram: remote.diagram, diagramBase: remote.diagram_version } : {}) } : fresh(remote);
        cache.current.set(key, next); current.current = next; setDraft(next);
        setStatus("Подключено · обновление каждые 3 секунды");
      } catch(e) {
        if (!canceled) {
          setStatus("Связь потеряна. Черновик сохранён в этом окне.");
          if (e instanceof ApiError && [401,403,404].includes(e.status)) {
            const prior=cache.current.get(key);
            if(prior) { const next={...prior,room:{...prior.room,can_edit:false}};cache.current.set(key,next);current.current=next;setDraft(next); }
          }
        }
      } finally { if (!canceled) timer = setTimeout(refresh, 3000); }
    }
    void refresh();
    return () => { canceled = true; clearTimeout(timer); };
  }, [active, repo, roomID, base]);
  useEffect(() => {
    if (!holder.current || !draft) return;
    const el = document.createElement("mango-diagram") as Canvas;
    const changed = (e: Event) => {
      const d = current.current; if (!d || !d.room.can_edit) return;
      update({ ...d, diagram: (e as CustomEvent<Diagram>).detail, diagramDirty: true });
    };
    el.addEventListener("diagram-change", changed);
    holder.current.append(el); canvas.current = el;
    el.value = draft.diagram; el.disabled = !draft.room.can_edit;
    return () => { el.removeEventListener("diagram-change", changed); el.remove(); canvas.current = null; };
    // One canvas per room; polling must not recreate it during a drag.
  }, [draft?.room.id]);
  useEffect(() => {
    if(canvas.current && draft) { canvas.current.value=draft.diagram; canvas.current.disabled=!draft.room.can_edit || saving; }
  }, [draft, saving]);

  async function create() {
    if (!title.trim() || saving) return;
    const chosenRepo=repo; setSaving(true); setError("");
    try {
      const id=crypto.randomUUID();
      await api(base,{method:"POST",body:JSON.stringify({id,title:title.trim()})});
      if(selected.current.split("/").slice(0,2).join("/")!==chosenRepo)return;
      setRooms(r=>[{id,title:title.trim()},...r]);setRoomID(id);setTitle("");
    } catch(e) {setError((e as Error).message);} finally {setSaving(false);}
  }
  async function save(kind: "code" | "diagram", overwrite = false) {
    const d=current.current;if(!d || saving || !d.room.can_edit)return;
    if(overwrite && !window.confirm("Сохранить ваш вариант вместо последнего варианта другого участника?"))return;
    const key=selected.current;
    const version=kind==="code"?(overwrite?d.room.code_version:d.codeBase):(overwrite?d.room.diagram_version:d.diagramBase);
    const payload=kind==="code"?{version,code:d.code,language:d.language}:{version,diagram:d.diagram};
    setSaving(true);setError("");
    try {
      const result=await api<{version:number}>(base+"/"+roomID+"/"+kind,{method:"PUT",body:JSON.stringify(payload)});
      const latest=cache.current.get(key)||d;
      const next=kind==="code"?{...latest,codeBase:result.version,codeDirty:latest.code!==d.code||latest.language!==d.language,
        room:{...latest.room,code:d.code,language:d.language,code_version:result.version}}:
        {...latest,diagramBase:result.version,diagramDirty:!equal(latest.diagram,d.diagram),room:{...latest.room,diagram:d.diagram,diagram_version:result.version}};
      cache.current.set(key,next);if(selected.current===key){current.current=next;setDraft(next);setStatus("Изменения сохранены для участников проекта");}
    } catch(e) {setError((e as Error).message);} finally {setSaving(false);}
  }
  function useRemote(kind: "code" | "diagram") {
    const d=current.current;if(!d || !window.confirm("Заменить ваш несохранённый черновик последним вариантом комнаты?"))return;
    update(kind==="code"?{...d,code:d.room.code,language:d.room.language,codeBase:d.room.code_version,codeDirty:false}:
      {...d,diagram:d.room.diagram,diagramBase:d.room.diagram_version,diagramDirty:false});setError("");
  }
  const codeConflict=!!draft?.codeDirty && draft.codeBase!==draft.room.code_version;
  const diagramConflict=!!draft?.diagramDirty && draft.diagramBase!==draft.room.diagram_version;
  return <section className="collaboration" hidden={!active} aria-label="Совместный редактор и доска">
    <div className="collab-heading"><div><h1>Код и доска</h1><p className="muted">Обсуждайте код и рисуйте схемы в общей комнате проекта.</p></div>
      <label>Проект<select aria-label="Проект комнаты" value={repo} onChange={e=>{if(e.target.value===repo)return;setRepo(e.target.value);setRoomID("");setDraft(null);setRooms([]);setCanCreate(false);setError("");}}>{repos.map(r=><option key={r.id} value={r.full_name}>{r.full_name}</option>)}</select></label>
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="collab-layout"><aside className="collab-rooms"><h2>Комнаты</h2>
      {canCreate && <form onSubmit={e=>{e.preventDefault();void create();}}><label>Новая комната<input maxLength={120} value={title} onChange={e=>setTitle(e.target.value)} placeholder="Например, архитектура API"/></label><button disabled={saving||!title.trim()}>Создать комнату</button></form>}
      {rooms.map(r=><button className={r.id===roomID?"selected":""} key={r.id} onClick={()=>{setRoomID(r.id);setError("");}}>{r.title}{cache.current.get(repo+"/"+r.id)?.codeDirty||cache.current.get(repo+"/"+r.id)?.diagramDirty?" · черновик":""}</button>)}
      {!rooms.length && <p className="muted">Здесь появятся комнаты выбранного проекта.</p>}
    </aside><div className="collab-workspace">{!draft?<div className="card collab-empty"><h2>{roomID?"Открываем комнату…":"Место для совместной работы"}</h2><p>Выберите комнату или создайте новую. Доступ определяется правами участников проекта.</p></div>:<>
      <div className="collab-status"><h2>{draft.room.title}</h2><span role="status">{status}</span>{!draft.room.can_edit&&<strong>Только просмотр</strong>}</div>
      <section className="card collab-code"><div className="collab-toolbar"><h3>Редактор кода</h3><select aria-label="Язык кода" disabled={!draft.room.can_edit||saving} value={draft.language} onChange={e=>update({...draft,language:e.target.value,codeDirty:true})}>{languages.map(l=><option key={l}>{l}</option>)}</select><button disabled={!draft.codeDirty||saving||!draft.room.can_edit||codeConflict} onClick={()=>void save("code")}>{draft.codeDirty?"Сохранить код":"Код сохранён"}</button></div>
        <textarea className="collab-source" aria-label="Код комнаты" spellCheck={false} autoCapitalize="off" autoCorrect="off" maxLength={100000} readOnly={!draft.room.can_edit||saving} value={draft.code} onChange={e=>update({...draft,code:e.target.value,codeDirty:true})} onKeyDown={e=>{if(e.key==="Tab"&&!e.shiftKey&&draft.room.can_edit&&!saving){e.preventDefault();const input=e.currentTarget,a=input.selectionStart,b=input.selectionEnd;update({...draft,code:draft.code.slice(0,a)+"  "+draft.code.slice(b),codeDirty:true});requestAnimationFrame(()=>input.setSelectionRange(a+2,a+2));}}}/>
        <small className="muted">{draft.code.split("\n").length} строк · {draft.code.length.toLocaleString("ru-RU")} / 100 000 символов · Tab — отступ, Shift+Tab — переход к кнопкам</small>
        {codeConflict&&<div className="collab-conflict" role="alert"><strong>Другой участник изменил код. Ваш черновик сохранён.</strong><details><summary>Посмотреть последнюю версию</summary><pre>{draft.room.code}</pre></details><button onClick={()=>useRemote("code")}>Принять последнюю версию</button><button disabled={saving||!draft.room.can_edit} onClick={()=>void save("code",true)}>Сохранить мой вариант поверх неё</button></div>}
      </section>
      <section className="card collab-board"><div className="collab-toolbar"><h3>Общая доска</h3><button disabled={!draft.diagramDirty||saving||!draft.room.can_edit||diagramConflict} onClick={()=>void save("diagram")}>{draft.diagramDirty?"Сохранить схему":"Схема сохранена"}</button></div><div ref={holder}/>
        {diagramConflict&&<div className="collab-conflict" role="alert"><strong>Схема изменена другим участником. Ваш вариант сохранён в этом окне.</strong><button onClick={()=>useRemote("diagram")}>Принять последнюю схему</button><button disabled={saving||!draft.room.can_edit} onClick={()=>void save("diagram",true)}>Сохранить мой вариант поверх неё</button></div>}
      </section>
    </>}</div></div>
  </section>;
}
