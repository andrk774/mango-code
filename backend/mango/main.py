import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote, unquote

import httpx
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from psycopg.types.json import Jsonb
from . import db
from .config import settings
from .gitea import Gitea
from .security import encrypt, decrypt, redact, safe_file
from . import oauth
from . import rate_limit
from .workflow_contracts import Criterion, Handoff, Confirmation, request_hash, revision, documentation_path


@asynccontextmanager
async def lifespan(app):
    if not settings.secret_key or len(settings.worker_token) < 32 or len(settings.webhook_secret) < 32:
        raise RuntimeError('Run scripts/setup.py to configure unique secrets')
    encrypt('startup validation')
    db.migrate()
    oauth.migrate()
    from .imports import loop
    scheduler = asyncio.create_task(loop())
    try:
        yield
    finally:
        scheduler.cancel()
        await asyncio.gather(scheduler, return_exceptions=True)


app = FastAPI(title='Mango Code', lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Validation errors must never echo passwords or personal tokens.
    return JSONResponse(status_code=422, content={'detail': 'Некорректные данные: ' + '; '.join('.'.join(map(str, e['loc'][1:])) + ': ' + e['msg'] for e in exc.errors())})


def session_user(user):
    return {key: user.get(key) for key in ('id','login','full_name','is_admin')}


@app.middleware('http')
async def security_headers(request, call_next):
    request_id = secrets.token_hex(8)
    wait = await asyncio.to_thread(rate_limit.check, request)
    if wait:
        return JSONResponse(status_code=429, content={'detail': 'Слишком много попыток входа. Повторите через минуту.'},
                            headers={'Retry-After': str(wait), 'Cache-Control': 'no-store', 'X-Request-ID': request_id})
    if request.method in ('POST','PUT','DELETE','PATCH') and request.url.path.startswith('/api/') and request.headers.get('X-Mango-Request') != '1':
        return Response('Missing request header', status_code=403)
    # Content-Length alone is not trusted: bound streamed bodies too.
    if request.method in ('POST','PUT','PATCH'):
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 1_000_000:
                return Response('Body too large', status_code=413)
        request._body = bytes(body)
    try:
        response = await call_next(request)
    except httpx.HTTPError:
        response = Response('Upstream unavailable', status_code=503)
    response.headers['X-Request-ID'] = request_id
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


async def session(request: Request):
    value = request.cookies.get('mango_session', '')
    with db.connection() as conn:
        row = conn.execute('SELECT * FROM sessions WHERE id=%s AND expires_at>now()', (hashlib.sha256(value.encode()).hexdigest(),)).fetchone()
    if not row:
        raise HTTPException(401, 'Войдите через токен Gitea')
    client = Gitea(await oauth.session_token(row))
    user = await client.user()
    if user['id'] != row['user_id'] or user.get('prohibit_login') or user.get('active') is False:
        raise HTTPException(401, 'Сессия недействительна')
    return user, client, row


class Login(BaseModel):
    token: str = Field(min_length=20, max_length=512)


@app.post('/api/session')
async def login(data: Login, response: Response):
    user = await Gitea(data.token).user()
    if user.get('prohibit_login') or user.get('active') is False:
        raise HTTPException(403, 'Учётная запись отключена')
    value = secrets.token_urlsafe(48)
    with db.connection() as conn:
        conn.execute('DELETE FROM sessions WHERE expires_at<now()')
        conn.execute('INSERT INTO sessions(id,user_id,login,token) VALUES(%s,%s,%s,%s)', (hashlib.sha256(value.encode()).hexdigest(), user['id'], user['login'], encrypt(data.token)))
        db.audit(conn, user['id'], 'session.created')
    response.set_cookie('mango_session', value, httponly=True, secure=settings.secure_cookie, samesite='strict', max_age=43200)
    return session_user(user)


@app.get('/api/session')
async def current_session(auth=Depends(session)):
    return session_user(auth[0])


@app.delete('/api/session')
async def logout(response: Response, auth=Depends(session)):
    with db.connection() as conn:
        conn.execute('DELETE FROM sessions WHERE id=%s', (auth[2]['id'],))
    response.delete_cookie('mango_session')
    return {'ok': True}


@app.get('/api/repos')
async def repos(auth=Depends(session)):
    results = []
    for page in range(1, 21):
        rows = await auth[1].request('GET','/user/repos', params={'limit':50,'page':page})
        results.extend(r for r in rows if r.get('permissions',{}).get('pull'))
        if len(rows)<50:
            break
    return results


@app.get('/api/repos/{owner}/{repo}/branches')
async def branches(owner: str, repo: str, auth=Depends(session)):
    await auth[1].repo(owner+'/'+repo)
    return await auth[1].branches(owner+'/'+repo)


class NewTask(BaseModel):
    repo: str = Field(pattern=r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
    branch: str = Field(min_length=1, max_length=200)
    kind: Literal['question','review','explain','fix','ci']
    prompt: str = Field(default='', max_length=8000)
    files: list[str] = Field(min_length=1, max_length=24)
    new_files: list[str] = Field(default_factory=list, max_length=12)
    ci_runtime: Literal['python','node','go'] = 'python'
    max_attempts: int = Field(default=1, ge=1, le=3)
    context_scope: Literal['selected','repository'] = 'selected'
    workflow: Literal['general','plan','docs','tests'] = 'general'
    project_rules: list[str] = Field(default_factory=list, max_length=4)
    budget: float = Field(default=0, ge=0, le=100, validate_default=True)

    @field_validator("budget")
    @classmethod
    def validate_charge(cls, amount, info):
        # The deployment, never the request, selects the provider.
        if amount == 0 and info.data.get("kind") != "ci" and os.getenv("MODEL_PROVIDER") != "local":
            raise ValueError("Для внешней модели нужен положительный бюджет")
        return amount

    pr_number: int | None = Field(default=None, gt=0)
    ci_command: list[str] | None = Field(default=None, min_length=1, max_length=32)
    ci_task_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    expected_source_sha: str | None = Field(default=None, pattern=r'^(?:[a-f0-9]{40}|[a-f0-9]{64})$')
    request_id: uuid.UUID | None = None
    acceptance: list['Criterion'] = Field(default_factory=list, max_length=20)


async def get_authorized_task(task_id, auth):
    with db.connection() as conn:
        task = conn.execute('SELECT * FROM tasks WHERE id=%s AND user_id=%s', (task_id,auth[0]['id'])).fetchone()
    if not task:
        raise HTTPException(404, 'Задача не найдена')
    await auth[1].repo(task['repo'])
    return task


@app.post('/api/tasks', status_code=201)
async def new_task(data: NewTask, auth=Depends(session)):
    return await create_task(data, auth)


async def create_task(data: NewTask, auth, handoff_context=None, handoff_identity=None):
    from .ai_workflows import contract
    fingerprint = request_hash(data.model_dump(mode='json'), handoff_identity if handoff_identity is not None else handoff_context)
    if data.request_id:
        with db.connection() as conn:
            previous = conn.execute('SELECT * FROM tasks WHERE id=%s AND user_id=%s', (data.request_id, auth[0]['id'])).fetchone()
        if previous:
            expected = fingerprint
            if handoff_identity is not None and previous['params'].get('_request_hash_version') != 2:
                # Preserve retries of previously queued envelopes under their original contract.
                expected = request_hash(data.model_dump(mode='json'), handoff_context)
            if previous['params'].get('_request_hash') != expected:
                raise HTTPException(409, 'Этот идентификатор уже использован для другой задачи')
            return db.public_task(await get_authorized_task(data.request_id, auth))
    try:
        contract(data.kind, data.workflow)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if len(set(data.project_rules)) != len(data.project_rules) or (data.kind == 'ci' and data.project_rules):
        raise HTTPException(422, 'Выберите разные файлы правил для ИИ-задачи')
    if len({c.id for c in data.acceptance}) != len(data.acceptance) or any(not c.text.strip() for c in data.acceptance):
        raise HTTPException(422, 'Критерии должны быть непустыми и иметь разные идентификаторы')
    if any(c.type == 'check' for c in data.acceptance) and (data.kind not in ('ci', 'fix') or not data.ci_command):
        raise HTTPException(422, 'Критерий проверки требует CI-команду для ci/fix')
    if data.workflow == 'docs' and data.kind == 'fix' and not any(documentation_path(p) for p in data.files + data.new_files):
        raise HTTPException(422, 'Выберите существующий или новый файл документации')
    if data.budget > settings.max_task_budget:
        raise HTTPException(422, 'Превышен бюджет задачи')
    for path in data.files + data.new_files + data.project_rules:
        try:
            safe_file(path)
            if path.startswith(('.github/','.gitea/')):
                raise ValueError('Workflow edits are not permitted')
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    repository = await auth[1].repo(data.repo)
    if data.kind in ('fix','review','ci') and not repository.get('permissions',{}).get('push'):
        raise HTTPException(403,'Для публикации нужны права записи')
    if data.kind=='fix':
        protection=await auth[1].request('GET',f'/repos/{data.repo}/branch_protections/{quote(repository["default_branch"],safe="")}')
        if protection.get('enable_push',True) or protection.get('enable_force_push',True):
            raise HTTPException(422,'Сначала защитите основную ветку: запрет прямого push и force push')
    if data.kind=='review':
        if not data.pr_number:
            raise HTTPException(422,'Укажите PR')
        pull = await auth[1].pull(data.repo,data.pr_number)
        if pull['head']['repo']['id'] != repository['id']:
            raise HTTPException(422,'В первой версии review поддерживает PR внутри одного репозитория')
        sha = pull['head']['sha']
    else:
        branch = await auth[1].request('GET',f'/repos/{data.repo}/branches/{quote(data.branch,safe="")}')
        sha = branch['commit']['id']
    if data.expected_source_sha and sha != data.expected_source_sha:
        raise HTTPException(409, 'Commit ветки отличается от переданного контекста; подготовьте задачу заново')
    params = data.model_dump(mode='json')
    params['_request_hash'] = fingerprint
    if handoff_identity is not None:
        params['_request_hash_version'] = 2
    if handoff_context:
        params.update(handoff_context)
    if data.parent_task_id:
        previous = await get_authorized_task(data.parent_task_id, auth)
        if previous['repo'] != data.repo or previous['branch'] != data.branch:
            raise HTTPException(422, 'Продолжение сессии должно использовать тот же репозиторий и ветку')
        if previous['state'] in ('queued', 'running'):
            raise HTTPException(409, 'Дождитесь завершения предыдущего шага или остановите его')
        history = list(previous['params'].get('conversation', []))[-6:]
        history.extend([
            {'role': 'user', 'text': redact(previous['params'].get('prompt', ''))[:3000], 'sha': previous['source_sha']},
            {'role': 'assistant', 'text': redact(str((previous.get('result') or {}).get('text', previous.get('error') or 'Ответ отсутствует')))[:5000], 'sha': previous['source_sha']},
        ])
        params['conversation'] = history[-8:]
        params['session_id'] = previous['params'].get('session_id') or str(previous['id'])
    if data.kind=='explain':
        if not data.ci_task_id:
            raise HTTPException(422,'Укажите задачу CI для объяснения')
        previous = await get_authorized_task(data.ci_task_id,auth)
        ci = (previous.get('result') or {}).get('ci')
        if previous['repo'] != data.repo or not ci:
            raise HTTPException(422,'Нет результатов CI в этом репозитории')
        params['ci'] = ci
    if data.kind=='ci' and not data.ci_command:
        raise HTTPException(422,'Укажите команду CI массивом аргументов')
    task_id = db.enqueue(auth[0], auth[2]['token'],data.repo,sha,params)
    return db.public_task(await get_authorized_task(task_id,auth))


@app.post('/api/handoffs', status_code=201)
async def import_handoff(data: Handoff, auth=Depends(session)):
    if len(data.model_dump_json().encode()) > 64000:
        raise HTTPException(413, 'Пакет передачи превышает 64 КиБ')
    try:
        task = NewTask.model_validate({**data.task, 'repo': data.project.repo, 'branch': data.project.branch,
                                       'expected_source_sha': data.project.source_sha, 'request_id': data.request_id})
    except ValidationError:
        raise HTTPException(422, 'Некорректные параметры передаваемой задачи') from None
    paths = [f.path for f in data.context]
    if len(set(paths)) != len(paths) or set(paths) != set(task.files + task.project_rules):
        raise HTTPException(422, 'Хеши должны соответствовать выбранным исходникам и правилам')
    def clean(value):
        if isinstance(value, str):
            token = getattr(auth[1], 'token', '')
            return redact(value.replace(token, '[REDACTED]') if token else value)
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        return value
    context = {'conversation': clean([m.model_dump() for m in data.conversation]),
               'handoff_plan': clean(data.plan), 'handoff_context': [entry.model_dump() for entry in data.context]}
    # Hash the original envelope before session-dependent redaction. Persist only
    # the digest and cleaned context, so a new login cannot change request identity.
    identity = {'handoff_sha256': request_hash(data.model_dump(mode='json'))}
    # A lost response can be retried even after the branch moved. create_task
    # checks ownership, the complete request hash and current repository access.
    with db.connection() as conn:
        previous = conn.execute('SELECT id FROM tasks WHERE id=%s AND user_id=%s', (data.request_id, auth[0]['id'])).fetchone()
    if previous:
        return await create_task(task, auth, context, identity)
    await auth[1].repo(data.project.repo)
    for entry in data.context:
        try:
            safe_file(entry.path)
        except ValueError:
            raise HTTPException(422, 'Недопустимый файл контекста') from None
        content = await auth[1].file(data.project.repo, entry.path, data.project.source_sha)
        if hashlib.sha256(content.encode()).hexdigest() != entry.sha256:
            raise HTTPException(409, 'Содержимое файла отличается от переданного commit: ' + entry.path)
    return await create_task(task, auth, context, identity)


@app.get('/api/tasks/{task_id}/handoff')
async def export_handoff(task_id: uuid.UUID, auth=Depends(session)):
    task = await get_authorized_task(task_id, auth)
    public = db.public_task(task)
    return {'format': 'mango-result/v1', 'id': str(task['id']), 'title': redact(task['params'].get('prompt', ''))[:200],
            'project': {'repo': task['repo'], 'branch': task['params']['branch'], 'source_sha': task['source_sha']},
            'result_sha': (public.get('result') or {}).get('result_sha'), 'state': task['state'],
            'result': public.get('result'), 'acceptance': public['acceptance_status'],
            'plan': task['params'].get('handoff_plan'), 'historical': True}


@app.post('/api/tasks/{task_id}/acceptance')
async def confirm_acceptance(task_id: uuid.UUID, data: Confirmation, auth=Depends(session)):
    task = await get_authorized_task(task_id, auth)
    criterion = next((c for c in task['params'].get('acceptance', []) if c['id'] == data.criterion_id and c['type'] == 'manual'), None)
    if not criterion:
        raise HTTPException(422, 'Ручной критерий не найден')
    if task['state'] != 'succeeded' or task['stale'] or revision(task) != data.revision:
        raise HTTPException(409, 'Подтверждение относится к другой или незавершённой ревизии')
    if task['kind'] == 'review':
        current_sha = (await auth[1].pull(task['repo'], task['params']['pr_number']))['head']['sha']
    else:
        branch = 'mango/task-' + str(task_id) if task['kind'] == 'fix' else task['params']['branch']
        current = await auth[1].request('GET', f'/repos/{task["repo"]}/branches/{quote(branch, safe="")}')
        current_sha = current['commit']['id']
    if current_sha != data.revision:
        raise HTTPException(409, 'Ревизия изменилась; старый результат нельзя подтвердить для новых файлов')
    with db.connection() as conn:
        latest = conn.execute('SELECT * FROM tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if latest['stale'] or revision(latest) != data.revision or latest['state'] != 'succeeded':
            raise HTTPException(409, 'Состояние задачи изменилось')
        params = latest['params']
        params.setdefault('acceptance_evidence', {})[data.criterion_id] = {'revision': data.revision, 'time': datetime.now(timezone.utc).isoformat(), 'source': 'user', 'user_id': auth[0]['id']}
        conn.execute('UPDATE tasks SET params=%s WHERE id=%s', (Jsonb(params), task_id))
        db.audit(conn, auth[0]['id'], 'task.acceptance_confirmed', task_id, data.criterion_id)
    return db.public_task(await get_authorized_task(task_id, auth))


@app.get('/api/tasks')
async def task_list(auth=Depends(session)):
    with db.connection() as conn:
        tasks = conn.execute('SELECT * FROM tasks WHERE user_id=%s ORDER BY created_at DESC LIMIT 100',(auth[0]['id'],)).fetchall()
    allowed = {}
    result = []
    for task in tasks:
        if task['repo'] not in allowed:
            try:
                await auth[1].repo(task['repo'])
                allowed[task['repo']] = True
            except HTTPException as exc:
                if exc.status_code!=403:
                    raise
                allowed[task['repo']] = False
        if allowed[task['repo']]:
            result.append(db.public_task(task))
    return result


@app.get('/api/tasks/{task_id}')
async def task_get(task_id: uuid.UUID, auth=Depends(session)):
    task=db.public_task(await get_authorized_task(task_id,auth))
    with db.connection() as conn:
        rows=conn.execute('SELECT action,created_at,detail FROM audit WHERE task_id=%s ORDER BY id',(task_id,)).fetchall()
    task['logs']=[str(row['created_at'])+' '+row['action']+(' '+row['detail'] if row['detail'] else '') for row in rows]
    return task


@app.post('/api/tasks/{task_id}/cancel')
async def task_cancel(task_id: uuid.UUID, auth=Depends(session)):
    await get_authorized_task(task_id,auth)
    db.finish(task_id,'cancelled',error='Отменено пользователем')
    return db.public_task(await get_authorized_task(task_id,auth))


@app.get('/api/tasks/{task_id}/thread')
async def task_thread(task_id: uuid.UUID, auth=Depends(session)):
    task = await get_authorized_task(task_id, auth)
    root = task['params'].get('session_id') or str(task['id'])
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE user_id=%s AND repo=%s AND (id=%s OR params->>'session_id'=%s) ORDER BY created_at LIMIT 101",
                            (auth[0]['id'], task['repo'], root, root)).fetchall()
    return {'id': root, 'tasks': [db.public_task(row) for row in rows[:100]], 'truncated': len(rows)>100}


@app.get('/api/tasks/{task_id}/artifacts/{index}')
async def artifact_get(task_id: uuid.UUID, index: int, auth=Depends(session)):
    task=await get_authorized_task(task_id,auth)
    artifacts=((task.get('result') or {}).get('ci') or {}).get('artifacts',[])
    if index < 0 or index >= len(artifacts):
        raise HTTPException(404,'Artifact not found')
    item=artifacts[index]
    try:
        name=item['name']
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',name) or name in ('.','..'):
            raise ValueError()
        content=base64.b64decode(item['base64'],validate=True)
        if len(content)>16384 or len(content)!=item['size']:
            raise ValueError()
    except (ValueError,KeyError,TypeError):
        raise HTTPException(422,'Invalid artifact') from None
    return Response(content,media_type='application/octet-stream',headers={
        'Content-Disposition':f'attachment; filename="{name}"',
        'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store'})


@app.get('/api/audit')
async def audit_log(auth=Depends(session)):
    with db.connection() as conn:
        rows = conn.execute('SELECT * FROM audit WHERE user_id=%s ORDER BY id DESC LIMIT 200',(auth[0]['id'],)).fetchall()
    # Task metadata is itself permission-protected after membership revocation.
    result=[]
    for row in rows:
        if row['task_id']:
            try:
                await get_authorized_task(row['task_id'],auth)
            except HTTPException as exc:
                if exc.status_code in (403,404):
                    continue
                raise
        result.append(row)
    return result


@app.get('/api/settings')
async def public_settings(auth=Depends(session)):
    with db.connection() as conn:
        active=conn.execute("SELECT count(*) AS n FROM workers WHERE last_seen>now()-interval '60 seconds'").fetchone()['n']
        budgets=conn.execute('SELECT * FROM budgets WHERE subject=%s',('user:'+str(auth[0]['id']),)).fetchall()
    return dict(model=os.getenv('MODEL_NAME',''),endpoint=os.getenv('MODEL_ENDPOINT',''),
                provider=os.getenv('MODEL_PROVIDER','openai'),
                model_roles={role:os.getenv('MODEL_'+role.upper()+'_NAME','') or os.getenv('MODEL_NAME','') for role in ('explain','fix','plan')},
                workflows=['general','plan','docs','tests'],
                provider_configured=bool(os.getenv('MODEL_NAME') and os.getenv('MODEL_ENDPOINT') and os.getenv('MODEL_CONFIGURED','false').lower()=='true'),
                worker_available=bool(active),max_budget=settings.max_task_budget,max_parallel=settings.max_parallel,
                max_context_chars=int(os.getenv('MAX_CONTEXT_CHARS','48000')),gitea_url=settings.gitea_public_url,
                budgets=budgets, user_budget=settings.user_budget,org_budget=settings.org_budget)


@app.get('/healthz')
async def health():
    with db.connection() as conn:
        conn.execute('SELECT 1')
    return {'database':'ok'}


@app.get('/api/health')
async def readiness(auth=Depends(session)):
    with db.connection() as conn:
        active=conn.execute("SELECT count(*) AS n FROM workers WHERE last_seen>now()-interval '60 seconds'").fetchone()['n']
        queue=conn.execute("SELECT count(*) AS n FROM tasks WHERE state='queued' AND user_id=%s",(auth[0]['id'],)).fetchone()['n']
    return {'database':'ok','worker_available':bool(active),'queued':queue}


@app.post('/hooks/gitea')
async def webhook(request: Request):
    body=await request.body()
    signature=request.headers.get('X-Gitea-Signature','')
    if not hmac.compare_digest(signature,hmac.new(settings.webhook_secret.encode(),body,hashlib.sha256).hexdigest()):
        raise HTTPException(401,'Invalid signature')
    delivery=request.headers.get('X-Gitea-Delivery','')
    if not delivery or len(delivery)>128:
        raise HTTPException(400,'Delivery ID required')
    try:
        payload=json.loads(body)
    except ValueError:
        raise HTTPException(400,'Invalid JSON')
    digest=hashlib.sha256(body).hexdigest()
    with db.connection() as conn:
        inserted=conn.execute('INSERT INTO deliveries(id,digest) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING id',(delivery,digest)).fetchone()
        if not inserted:
            previous=conn.execute('SELECT digest FROM deliveries WHERE id=%s',(delivery,)).fetchone()
            if previous['digest']!=digest:
                raise HTTPException(409,'Delivery content mismatch')
            return {'duplicate':True}
        repo=payload.get('repository',{}).get('full_name')
        head=payload.get('after') or payload.get('pull_request',{}).get('head',{}).get('sha')
        if repo and head:
            branch=payload.get('ref','').removeprefix('refs/heads/')
            if branch:
                conn.execute('UPDATE tasks SET stale=true WHERE repo=%s AND branch=%s AND source_sha<>%s',(repo,branch,head))
            else:
                number=payload.get('number') or payload.get('pull_request',{}).get('number')
                conn.execute("UPDATE tasks SET stale=true WHERE repo=%s AND params->>'pr_number'=%s AND source_sha<>%s",(repo,str(number),head))
    return {'duplicate':False}


async def worker_auth(request: Request):
    if not settings.worker_token or not hmac.compare_digest(request.headers.get('Authorization',''),'Bearer '+settings.worker_token):
        raise HTTPException(401,'Worker authentication required')


@app.get('/internal/metrics', dependencies=[Depends(worker_auth)])
async def metrics():
    with db.connection() as conn:
        states=conn.execute('SELECT state,count(*) AS n FROM tasks GROUP BY state').fetchall()
        active=conn.execute("SELECT count(*) AS n FROM workers WHERE last_seen>now()-interval '60 seconds'").fetchone()['n']
        expired=conn.execute("SELECT count(*) AS n FROM tasks WHERE state='running' AND lease_until<now()").fetchone()['n']
    lines=['# TYPE mango_tasks gauge']
    for state in ('queued','running','succeeded','failed','cancelled','timed_out'):
        count=next((r['n'] for r in states if r['state']==state),0)
        lines.append(f'mango_tasks{{state="{state}"}} {count}')
    lines.extend(['# TYPE mango_workers_active gauge',f'mango_workers_active {active}',
                  '# TYPE mango_leases_expired gauge',f'mango_leases_expired {expired}'])
    return Response('\n'.join(lines)+'\n',media_type='text/plain; version=0.0.4')


async def leased_task(task_id,request):
    with db.connection() as conn:
        task=conn.execute('SELECT * FROM tasks WHERE id=%s',(task_id,)).fetchone()
    if not task or task['state']!='running' or not hmac.compare_digest(task['lease_token'] or '',request.headers.get('X-Task-Lease','')) or task['lease_until']<datetime.now(timezone.utc):
        raise HTTPException(409,'Task lease expired or cancelled')
    client=Gitea(await oauth.task_token(task['token'],task['user_id']))
    user=await client.user()
    if user['id']!=task['user_id']:
        raise HTTPException(403,'Identity changed')
    await client.repo(task['repo'])
    return task,client


class Claim(BaseModel):
    worker: str=Field(pattern=r'^[A-Za-z0-9_.-]{1,80}$')


@app.post('/internal/claim',dependencies=[Depends(worker_auth)])
async def worker_claim(data:Claim):
    task=db.claim(data.worker)
    if not task:
        return {'task':None}
    try:
        await Gitea(await oauth.task_token(task['token'],task['user_id'])).repo(task['repo'])
    except HTTPException:
        db.finish(task['id'],'failed',lease=task['lease_token'],error='Доступ отозван до запуска')
        return {'task':None}
    return {'task':{**db.public_task(task),**task['params'],'id':str(task['id']),'lease_token':task['lease_token']}}


@app.post('/internal/tasks/{task_id}/heartbeat',dependencies=[Depends(worker_auth)])
async def heartbeat(task_id:uuid.UUID,request:Request):
    task,_=await leased_task(task_id,request)
    with db.connection() as conn:
        conn.execute("UPDATE tasks SET lease_until=now()+make_interval(secs => %s) WHERE id=%s AND state='running' AND lease_token=%s",(settings.lease_seconds,task_id,task['lease_token']))
        conn.execute('UPDATE workers SET last_seen=now() WHERE id=%s',(task['worker'],))
    return {'cancelled':False}


class RPC(BaseModel):
    op:Literal['request','repo','file','pull','diff','snapshot']
    args:list=Field(default_factory=list,max_length=5)
    kwargs:dict=Field(default_factory=dict)


async def check_source(task,client):
    if task['kind']=='review':
        sha=(await client.pull(task['repo'],task['params']['pr_number']))['head']['sha']
    else:
        sha=(await client.request('GET',f"/repos/{task['repo']}/branches/{quote(task['branch'],safe='')}"))['commit']['id']
    if sha!=task['source_sha']:
        raise HTTPException(409,'Source SHA changed')


@app.post('/internal/tasks/{task_id}/gitea',dependencies=[Depends(worker_auth)])
async def gitea_rpc(task_id:uuid.UUID,data:RPC,request:Request):
    task,client=await leased_task(task_id,request)
    repo=task['repo']; prefix=f'/repos/{repo}'; branch='mango/task-'+str(task_id)
    args=data.args; kw=data.kwargs
    denied=HTTPException(403,'Operation outside task scope')
    if data.op!='request':
        if not args or args[0]!=repo or kw:
            raise denied
        if data.op=='repo' and len(args)==1:
            return {'value':await client.repo(repo)}
        if data.op=='snapshot' and len(args)==2 and (task['kind'] in ('ci','fix') or task['params'].get('context_scope')=='repository'):
            allowed=task['source_sha']
            if args[1]!=allowed and task['kind']=='fix':
                allowed=(await client.request('GET',prefix+'/branches/'+quote(branch,safe='')))['commit']['id']
            if args[1]!=allowed:
                raise denied
            from .snapshot import snapshot
            return {'value':await snapshot(client,repo,allowed)}
        if data.op in ('pull','diff') and len(args)==2 and args[1]==task['params'].get('pr_number'):
            await check_source(task,client)
            return {'value':await getattr(client,data.op)(*args)}
        if data.op=='file' and len(args)==3 and args[1] in task['params']['files'] + task['params'].get('new_files',[]) + task['params'].get('project_rules',[]):
            allowed_sha=task['source_sha']
            if args[2]!=allowed_sha and task['kind']=='fix':
                allowed_sha=(await client.request('GET',prefix+'/branches/'+quote(branch,safe='')))['commit']['id']
            if args[2]!=allowed_sha:
                raise denied
            content=await client.file(*args)
            if redact(content)!=content or client.token in content:
                raise HTTPException(422,'Potential secret in selected source; exclude this file')
            return {'value':content}
        raise denied
    if len(args)!=2 or not isinstance(args[1],str) or not args[1].startswith(prefix+'/') or set(kw)-{'json','params'}:
        raise denied
    method,path=args; suffix=unquote(path[len(prefix):]); body=kw.get('json',{}); params=kw.get('params',{})
    allowed=False
    if method=='GET' and suffix=='/branches/'+task['branch'] and not kw:
        allowed=True
    if method=='GET' and suffix.startswith('/contents/') and suffix[len('/contents/'):] in task['params']['files'] and params=={'ref':task['source_sha']} and 'json' not in kw:
        allowed=True
    if method=='POST':
        repository=await client.repo(repo)
        if not repository.get('permissions',{}).get('push'):
            raise denied
        await check_source(task,client)
        if task['kind']=='review' and suffix==f"/issues/{task['params']['pr_number']}/comments" and set(body)=={'body'} and isinstance(body['body'],str) and len(body['body'])<=50000:
            allowed=True
        if task['kind']=='fix':
            if suffix=='/branches' and body=={'new_branch_name':branch,'old_ref_name':task['source_sha']}:
                allowed=True
            if suffix=='/contents' and set(body)=={'branch','files','message'} and body['branch']==branch and isinstance(body['files'],list) and 1<=len(body['files'])<=24:
                allowed=True
                for edit in body['files']:
                    updating=set(edit)=={'operation','path','sha','content'} and edit['operation']=='update' and edit['path'] in task['params']['files']
                    creating=set(edit)=={'operation','path','content'} and edit['operation']=='create' and edit['path'] in task['params'].get('new_files',[])
                    if not (updating or creating) or edit['path'].startswith(('.github/','.gitea/')):
                        raise denied
                    content=base64.b64decode(edit['content'],validate=True).decode('utf-8')
                    if len(content)>32000 or redact(content)!=content or client.token in content:
                        raise denied
            if suffix=='/pulls' and set(body)=={'head','base','title','body'} and body['head']==branch and body['base']==task['branch'] and len(body['body'])<12000 and len(body['title'])<250:
                allowed=True
        if task['kind'] in ('ci','fix') and suffix.startswith('/statuses/'):
            checked=task['source_sha']
            if task['kind']=='fix':
                checked=(await client.request('GET',prefix+'/branches/'+quote(branch,safe='')))['commit']['id']
            if suffix=='/statuses/'+checked and set(body)=={'state','context','description'} and body['state'] in ('success','failure') and body['context']=='mango/ci' and len(body['description'])<250:
                allowed=True
        if allowed:
            with db.connection() as conn:
                db.audit(conn,task['user_id'],'publication.attempt',task_id,suffix)
    if not allowed:
        raise denied
    value=await client.request(method,path,**kw)
    if method=='GET' and suffix.startswith('/contents/'):
        value={key:value[key] for key in ('sha','type','size') if key in value}
    return {'value':value}


class Finish(BaseModel):
    state:Literal['succeeded','failed','cancelled','timed_out']
    result:dict|None=None
    error:str|None=Field(default=None,max_length=2000)


@app.post('/internal/tasks/{task_id}/finish',dependencies=[Depends(worker_auth)])
async def worker_finish(task_id:uuid.UUID,data:Finish,request:Request):
    task,client=await leased_task(task_id,request)
    if data.state=='succeeded':
        try:
            await check_source(task,client)
        except HTTPException as exc:
            if exc.status_code==409:
                db.finish(task_id,'failed',lease=task['lease_token'],error='Source SHA changed before result publication')
            raise
    result=data.result
    if result:
        encoded=json.dumps(result,ensure_ascii=False)
        if len(encoded)>150000:
            raise HTTPException(413,'Result too large')
        def clean(value):
            if isinstance(value,str):
                return redact(value.replace(client.token,'[REDACTED]'))
            if isinstance(value,list):
                return [clean(item) for item in value]
            if isinstance(value,dict):
                return {key:clean(item) for key,item in value.items()}
            return value
        result=clean(result)
        cost=result.get('estimated_cost_usd',result.get('estimated_cost'))
        result['estimated_cost']=cost
        if cost is not None and (not isinstance(cost,(int,float)) or not 0<=cost<=float(task['budget'])):
            raise HTTPException(422,'Invalid estimated cost')
    db.finish(task_id,data.state,lease=task['lease_token'],result=result,error=redact(data.error or ''))
    return {'ok':True}

from .users import router as users_router
app.include_router(users_router(session))

from .forge import router as forge_router
app.include_router(forge_router(session))
from .workbench import router as workbench_router
app.include_router(workbench_router(session))
app.include_router(oauth.router())
from .collaboration import router as collaboration_router
app.include_router(collaboration_router(session))
