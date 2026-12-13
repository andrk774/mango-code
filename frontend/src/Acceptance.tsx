import {useEffect, useRef, useState} from 'react';
import {api} from './api';
import type {Task} from './types';
const labels: Record<string,string> = {pending:'Ожидает проверки',stale:'Устарело',verified:'Проверка пройдена',confirmed:'Подтверждено пользователем',failed:'Проверка не пройдена'};
export function Acceptance({task}: {task: Task}) {
  const [status,setStatus]=useState(task.acceptance_status),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const generation=useRef(0);
  useEffect(()=>{generation.current++;setBusy(false);return()=>{generation.current++;};},[task.id,task.acceptance_status?.revision,task.state,task.stale]);
  useEffect(()=>{setStatus(task.acceptance_status);setError('');},[task]);
  async function confirm(id:string) {
    if(!status || !window.confirm('Подтвердить, что вы проверили этот результат на указанном SHA?')) return;
    const operation=generation.current;setBusy(true);setError('');
    try { const updated=await api<Task>(`/tasks/${task.id}/acceptance`,{method:'POST',body:JSON.stringify({criterion_id:id,revision:status.revision})});if(operation!==generation.current)return;if(updated.id!==task.id||updated.acceptance_status?.revision!==status.revision)throw Error('Ответ относится к другой задаче или ревизии');setStatus(updated.acceptance_status); }
    catch(e){if(operation===generation.current)setError(e instanceof Error ? e.message : 'Подтверждение не сохранено');}finally{if(operation===generation.current)setBusy(false);}
  }
  async function download() {
    const operation=generation.current;setBusy(true);setError('');
    try {
      const result=await api(`/tasks/${task.id}/handoff`);
      if(operation!==generation.current)return;
      const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
      const link=document.createElement('a');link.href=url;link.download=`mango-result-${task.id}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){if(operation===generation.current)setError(e instanceof Error ? e.message : 'Экспорт не выполнен');}finally{if(operation===generation.current)setBusy(false);}
  }
  return <section aria-label="Критерии готовности">
    {!!status?.criteria.length && <><h3>Критерии готовности</h3><p>{status.ready?'Критерии выполнены на записанном SHA':'Остались неподтверждённые критерии'}: <code>{status.revision}</code></p>
      <ul>{status.criteria.map(c=><li key={c.id}>{c.text} — {labels[c.status]||c.status} {c.type==='manual'&&c.status!=='confirmed'&&task.state==='succeeded'&&!task.stale&&<button disabled={busy} onClick={()=>confirm(c.id)}>Подтвердить результат</button>}</li>)}</ul>
      <p className="small muted">Подтверждения относятся к указанной ревизии. Установка и проверка локальных файлов учитываются отдельно.</p></>}
    <button disabled={busy} onClick={download}>Скачать контекст результата для IDE</button>
    {error&&<p role="alert">{error}</p>}
  </section>;
}
