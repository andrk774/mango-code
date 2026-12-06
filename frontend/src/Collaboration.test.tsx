// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Collaboration } from "./Collaboration";
import type { Repo } from "./types";

afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});
const repo={id:1,full_name:"team/project",default_branch:"main",permissions:{push:true}} as Repo;
const initial={id:"room-a",title:"Shared room",code:"original",language:"python",diagram:{nodes:[],edges:[]},code_version:1,diagram_version:1,can_edit:true};
const response=(body:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(body),{status,headers:{"Content-Type":"application/json"}}));

it("keeps loaded rooms when the current repository is selected again",async()=>{
  vi.stubGlobal('fetch',vi.fn(()=>response({items:[initial],can_edit:false})));
  render(<Collaboration repos={[repo]} active/>);
  await screen.findByRole('button',{name:'Shared room'});
  fireEvent.change(screen.getByLabelText('Проект комнаты'),{target:{value:repo.full_name}});
  expect(screen.getByRole('button',{name:'Shared room'})).toBeTruthy();
});

it("retains unsaved code while polling a newer remote version and blocks silent overwrite",async()=>{
  let remote={...initial};const writes:unknown[]=[];
  vi.stubGlobal("fetch",vi.fn((url:string,opts?:RequestInit)=>{
    if(url.endsWith('/rooms'))return response({items:[remote],can_edit:true});
    if(opts?.method==='PUT'){writes.push(JSON.parse(String(opts.body)));return response({version:2});}
    return response(remote);
  }));
  const view=render(<Collaboration repos={[repo]} active/>);
  fireEvent.click(await screen.findByRole('button',{name:'Shared room'}));
  const editor=await screen.findByRole('textbox',{name:'Код комнаты'}) as HTMLTextAreaElement;
  fireEvent.change(editor,{target:{value:'my unsaved change'}});
  remote={...remote,code:'remote participant',code_version:2};
  // Resuming the panel immediately polls instead of relying on a timer.
  view.rerender(<Collaboration repos={[repo]} active={false}/>);
  view.rerender(<Collaboration repos={[repo]} active/>);
  await screen.findByText('Другой участник изменил код. Ваш черновик сохранён.');
  expect(editor.value).toBe('my unsaved change');
  expect((screen.getByRole('button',{name:'Сохранить код'}) as HTMLButtonElement).disabled).toBe(true);
  expect(writes).toEqual([]);
  vi.spyOn(window,'confirm').mockReturnValue(true);
  fireEvent.click(screen.getByRole('button',{name:'Принять последнюю версию'}));
  expect(editor.value).toBe('remote participant');
});

it("preserves drafts across room navigation and saves independent diagram changes",async()=>{
  const roomB={...initial,id:'room-b',title:'Second room',code:'second'};const writes:{path:string;body:Record<string,unknown>}[]=[];
  vi.stubGlobal('fetch',vi.fn((path:string,opts?:RequestInit)=>{
    if(path.endsWith('/rooms'))return response({items:[initial,roomB],can_edit:true});
    if(opts?.method==='PUT'){writes.push({path,body:JSON.parse(String(opts.body))});return response({version:2});}
    return response(path.endsWith('/room-b')?roomB:initial);
  }));
  render(<Collaboration repos={[repo]} active/>);
  fireEvent.click(await screen.findByRole('button',{name:'Shared room'}));
  fireEvent.change(await screen.findByRole('textbox',{name:'Код комнаты'}),{target:{value:'private draft'}});
  fireEvent.click(screen.getByRole('button',{name:'Second room'}));
  await waitFor(()=>expect((screen.getByRole('textbox',{name:'Код комнаты'}) as HTMLTextAreaElement).value).toBe('second'));
  fireEvent.click(screen.getByRole('button',{name:/Shared room/}));
  await waitFor(()=>expect((screen.getByRole('textbox',{name:'Код комнаты'}) as HTMLTextAreaElement).value).toBe('private draft'));
  const canvas=document.querySelector('mango-diagram')!;
  const diagram={nodes:[{id:'n1',kind:'process',label:'API',x:80,y:80}],edges:[]};
  canvas.dispatchEvent(new CustomEvent('diagram-change',{detail:diagram,bubbles:true}));
  await waitFor(()=>expect((screen.getByRole('button',{name:'Сохранить схему'}) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Сохранить схему'}));
  await waitFor(()=>expect(writes).toHaveLength(1));
  expect(writes[0].body).toEqual({version:1,diagram});
  expect((screen.getByRole('textbox',{name:'Код комнаты'}) as HTMLTextAreaElement).value).toBe('private draft');
});

it("shows shared content read-only after write permission is revoked",async()=>{
  vi.stubGlobal('fetch',vi.fn((path:string)=>response(path.endsWith('/rooms')?{items:[initial],can_edit:false}:{...initial,can_edit:false})));
  render(<Collaboration repos={[repo]} active/>);
  fireEvent.click(await screen.findByRole('button',{name:'Shared room'}));
  expect((await screen.findByRole('textbox',{name:'Код комнаты'}) as HTMLTextAreaElement).readOnly).toBe(true);
  expect(screen.queryByRole('button',{name:'Создать комнату'})).toBeNull();
});
