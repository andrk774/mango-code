// @vitest-environment jsdom
import {afterEach, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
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
