// Real Chromium and built UI; API responses are explicit fixtures, no model/Gitea calls.
import { chromium } from '@playwright/test';
import http from 'node:http';
import { readFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';

const dist = path.resolve('dist');
const server = http.createServer(async (req, res) => {
  try {
    const file = path.resolve(dist, '.' + new URL(req.url, 'http://localhost').pathname);
    if (file !== dist && !file.startsWith(dist + path.sep)) throw Error('Invalid path');
    const target = file === dist ? path.join(dist, 'index.html') : file;
    res.setHeader('Content-Type', {'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml'}[path.extname(target)] || 'application/octet-stream');
    res.end(await readFile(target));
  } catch { res.writeHead(404); res.end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const browser = await chromium.launch({headless:true, ...(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {})});
await mkdir('test-results/ai-workflows', {recursive:true});
try {
  for (const width of [390, 900, 1440]) {
    const page = await browser.newPage({viewport:{width,height:1100}});
    let sent;
    const errors=[]; page.on('pageerror', e=>errors.push(e.message));
    const task={id:'fixture-task',repo:'team/project',branch:'main',kind:'question',workflow:'plan',state:'queued',source_sha:'a'.repeat(40),created_at:'2026-12-12T00:00:00Z',files:['app.py']};
    await page.route('**/api/**', async route => {
      const request=route.request(), url=new URL(request.url()); let data;
      if(url.pathname==='/api/session') data={id:1,login:'fixture'};
      else if(url.pathname==='/api/repos') data=[{id:1,full_name:'team/project',default_branch:'main',html_url:'https://git.example/team/project'}];
      else if(url.pathname.endsWith('/branches')) data=[{name:'main',commit:{id:task.source_sha}}];
      else if(url.pathname==='/api/settings') data={model:'fixture-main',model_roles:{plan:'fixture-planner'},endpoint:'https://model.example/v1',provider_configured:true,max_budget:1};
      else if(url.pathname==='/api/tasks' && request.method()==='POST') {sent=request.postDataJSON();data=task;}
      else if(url.pathname==='/api/tasks') data=sent?[task]:[];
      else if(url.pathname==='/api/audit') data=[];
      else if(url.pathname.endsWith('/thread')) data={tasks:[task],truncated:false};
      else if(url.pathname==='/api/tasks/fixture-task') data=task;
      else throw Error('Unexpected fixture request '+url.pathname);
      await route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
    });
    await page.goto('http://127.0.0.1:'+server.address().port);
    await page.getByRole('button',{name:'Создать задачу',exact:true}).click();
    await page.getByLabel('Ветка',{exact:true}).selectOption('main');
    await page.getByLabel('Сценарий',{exact:true}).selectOption('plan');
    await page.getByLabel('Описание задачи').fill('Подготовь план изменения API');
    await page.getByLabel('Критерии результата, по одному на строку').fill('План содержит ссылки на исходники');
    await page.getByLabel(/Файлы для контекста/).fill('app.py');
    await page.getByLabel(/Правила проекта/).fill('AGENTS.md');
    await page.getByText('fixture-planner',{exact:true}).waitFor();
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow '+width);
    await page.screenshot({path:`test-results/ai-workflows/plan-${width}.png`,fullPage:true});
    await page.getByRole('button',{name:'Поставить в очередь',exact:true}).click();
    await page.getByRole('button',{name:'Все задачи',exact:true}).waitFor();
    assert.equal(sent.kind,'question'); assert.equal(sent.workflow,'plan'); assert.deepEqual(sent.project_rules,['AGENTS.md']);assert.deepEqual(sent.acceptance,[{id:'manual-0',type:'manual',text:'План содержит ссылки на исходники'}]);
    assert.deepEqual(errors,[]); await page.close();
    console.log('PASS Chromium '+width+': plan, rules, model role, queue form; API substituted');
  }
} finally { await browser.close(); await new Promise(resolve=>server.close(resolve)); }
