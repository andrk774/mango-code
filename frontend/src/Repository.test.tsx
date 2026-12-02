// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { CreateRepository } from './Repository';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const response=(value: unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}}));

it('protects a new main branch by default',async()=>{
  let body: {require_ci?:boolean}={};const done=vi.fn();
  vi.stubGlobal('fetch',vi.fn((path,options)=>{
    if(options?.method==='POST'){body=JSON.parse(options.body);return response({id:1},201);}
    return response([]);
  }));
  render(<CreateRepository done={done} cancel={()=>{}}/>);
  expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(true);
  fireEvent.change(screen.getByLabelText('Название'),{target:{value:'new-project'}});
  fireEvent.click(screen.getByRole('button',{name:'Создать репозиторий'}));
  await waitFor(()=>expect(done).toHaveBeenCalledOnce());
  expect(body.require_ci).toBe(true);
});

it('restores an uncertain import and reconciles without offering unsafe retry',async()=>{
  const done=vi.fn();const calls:string[]=[];
  vi.stubGlobal('fetch',vi.fn((path,options)=>{
    calls.push(String(path));
    return response(options?.method==='POST'?{id:'job1',name:'project',state:'succeeded'}:[{id:'job1',name:'project',state:'uncertain',error:'Connection interrupted'}]);
  }));
  render(<CreateRepository done={done} cancel={()=>{}}/>);
  await screen.findByText(/нужна проверка результата/);
  expect(screen.queryByRole('button',{name:'Повторить после ошибки'})).toBeNull();
  expect(done).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Проверить результат'}));
  await waitFor(()=>expect(done).toHaveBeenCalledOnce());
  expect(calls).toContain('/api/forge/imports/job1/reconcile');
  expect(calls.some(x=>x.endsWith('/retry'))).toBe(false);
});
