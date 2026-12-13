// @vitest-environment jsdom
import {afterEach, expect, it, vi} from 'vitest';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {Acceptance} from './Acceptance';
import type {Task} from './types';
import {api} from './api';
vi.mock('./api',()=>({api:vi.fn()}));
afterEach(()=>{cleanup();vi.restoreAllMocks();});
it('manual acceptance sends the displayed revision and shows only server-confirmed evidence',async()=>{
 const task:Task={id:'task',repo:'team/project',kind:'question',state:'succeeded',source_sha:'a'.repeat(40),created_at:'2026-12-13',acceptance_status:{revision:'a'.repeat(40),ready:false,criteria:[{id:'ui',type:'manual',text:'Works',status:'pending'}]}};
 vi.spyOn(window,'confirm').mockReturnValue(true);
 vi.mocked(api).mockResolvedValue({...task,acceptance_status:{...task.acceptance_status,ready:true,criteria:[{id:'ui',type:'manual',text:'Works',status:'confirmed'}]}});
 render(<Acceptance task={task}/>);fireEvent.click(screen.getByRole('button',{name:'Подтвердить результат'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/tasks/task/acceptance',{method:'POST',body:JSON.stringify({criterion_id:'ui',revision:'a'.repeat(40)})}));
 await screen.findByText(/Критерии выполнены на записанном SHA/);
});
it('does not offer acceptance for a stale result',()=>{
 render(<Acceptance task={{id:'task',repo:'r/p',kind:'fix',state:'succeeded',stale:true,source_sha:'a'.repeat(40),created_at:'',acceptance_status:{revision:'a'.repeat(40),ready:false,criteria:[{id:'x',type:'manual',text:'UI',status:'stale'}]}}}/>);
 expect(screen.queryByRole('button',{name:'Подтвердить результат'})).toBeNull();
});
it('ignores an old confirmation after switching tasks or revisions',async()=>{
 const task:Task={id:'first',repo:'team/project',kind:'question',state:'succeeded',source_sha:'a'.repeat(40),created_at:'',acceptance_status:{revision:'a'.repeat(40),ready:false,criteria:[{id:'ui',type:'manual',text:'First result',status:'pending'}]}};
 let resolve!:(value:unknown)=>void;vi.mocked(api).mockImplementation(()=>new Promise(r=>{resolve=r;}) as ReturnType<typeof api>);
 vi.spyOn(window,'confirm').mockReturnValue(true);
 const view=render(<Acceptance task={task}/>);fireEvent.click(screen.getByRole('button',{name:'Подтвердить результат'}));
 const next:Task={...task,id:'second',acceptance_status:{revision:'b'.repeat(40),ready:false,criteria:[{id:'ui',type:'manual',text:'Second result',status:'pending'}]}};
 view.rerender(<Acceptance task={next}/>);
 await act(async()=>resolve({...task,acceptance_status:{...task.acceptance_status,ready:true,criteria:[{id:'ui',type:'manual',text:'First result',status:'confirmed'}]}}));
 expect(screen.queryByText(/First result/)).toBeNull();expect(screen.getByText(/Second result/)).toBeTruthy();expect(screen.queryByText(/Критерии выполнены/)).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Подтвердить результат'}));
 view.rerender(<Acceptance task={{...next,acceptance_status:{...next.acceptance_status!,revision:'c'.repeat(40)}}}/>);
 await act(async()=>resolve({...next,acceptance_status:{...next.acceptance_status,ready:true}}));
 expect(screen.queryByText(/Критерии выполнены/)).toBeNull();expect(screen.getByText('c'.repeat(40))).toBeTruthy();
});
