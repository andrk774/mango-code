"""Authenticated PR collaboration and bounded, local-only source inspection."""
import asyncio
import base64
import re
import uuid
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb
from . import db
from .security import redact

SHA = r'^[0-9a-f]{40,64}$'
SCAN_SLOTS = asyncio.Semaphore(2)
RULES = [
    ('private-key', 'Закрытый ключ', 'critical', 'secret', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----'), 'Отзовите ключ, удалите его из истории и используйте защищённое хранилище.'),
    ('github-token', 'Токен GitHub', 'high', 'secret', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b'), 'Отзовите токен у провайдера и проверьте журнал его использования.'),
    ('provider-key', 'Ключ AI-провайдера', 'high', 'secret', re.compile(r'\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}\b'), 'Замените ключ и передавайте его через защищённое хранилище сервера.'),
    ('aws-access-key', 'Идентификатор доступа AWS', 'high', 'secret', re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'), 'Проверьте активность ключа, отключите скомпрометированные учётные данные.'),
    ('dynamic-execution', 'Выполнение динамического кода', 'medium', 'code', re.compile(r'\b(?:eval|exec)\s*\([^\n]*(?:request\.|req\.|input\(|params\[)'), 'Проверьте путь пользовательского ввода. Замените динамическое выполнение явным набором разрешённых операций.'),
    ('shell-input', 'Ввод запроса в shell-команде', 'medium', 'code', re.compile(r'\b(?:exec|system|popen)\s*\([^\n]*(?:req\.|request\.|\$\{)'), 'Передавайте аргументы отдельно, исключите shell-интерполяцию и проверьте происхождение данных.'),
]


def inspect_source(path, content):
    findings = []
    for line_no, line in enumerate(content.splitlines(), 1):
        for rule, title, severity, category, pattern, advice in RULES:
            if pattern.search(line):
                # Never return a source excerpt, matched credential or secret hash.
                findings.append(dict(rule=rule, title=title, severity=severity,
                                     category=category, path=redact(path), line=line_no,
                                     confidence='signature' if category=='secret' else 'needs_review',
                                     remediation=advice))
                if len(findings)>=100:
                    return findings
    return findings


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_sha: str = Field(pattern=SHA)
    event: Literal['COMMENT','APPROVE','REQUEST_CHANGES'] = 'COMMENT'
    body: str = Field(min_length=1, max_length=10000)


class Scan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    branch: str = Field(min_length=1, max_length=200)
    expected_sha: str = Field(pattern=SHA)


class IssueInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1,max_length=200)
    body: str = Field(default='',max_length=10000)


class IssueState(BaseModel):
    model_config = ConfigDict(extra='forbid')
    state: Literal['open','closed']


async def scan_source(client, name, sha):
    tree = await client.request('GET', f'/repos/{name}/git/trees/{sha}', params={'recursive':True})
    if tree.get('truncated') or len(tree.get('tree', []))>5000:
        raise HTTPException(413, 'Дерево превышает лимит проверки; результат не засчитывается')
    files = [x for x in tree.get('tree', []) if x.get('type')!='tree']
    findings=[]; skipped=[]; scanned=0; total=0; capped=False
    for entry in files:
        path=entry.get('path', '')
        if (entry.get('type')!='blob' or entry.get('mode') not in ('100644','100755')
                or entry.get('size',0)>200000 or scanned>=128 or total>=4000000 or len(findings)>=200):
            skipped.append(redact(path)); continue
        blob=await client.request('GET', f"/repos/{name}/git/blobs/{entry['sha']}")
        raw=base64.b64decode(''.join(blob['content'].split()), validate=True)
        total+=len(raw)
        if len(raw)>200000 or total>4000000 or b'\x00' in raw:
            skipped.append(redact(path)); continue
        try: content=raw.decode('utf-8')
        except UnicodeError:
            skipped.append(redact(path)); continue
        scanned+=1
        found=inspect_source(path, content)
        capped=capped or len(found)>=100
        findings.extend(found)
    return dict(engine='mango-source-rules/1', scope='current_commit_text_files',
                scanned_files=scanned, total_files=len(files), skipped_files=skipped,
                complete=not skipped and not capped and len(findings)<200, findings=findings[:200],
                findings_truncated=capped or len(findings)>=200,
                checked_at=datetime.now(timezone.utc).isoformat(),
                limitations='Проверяются известные сигнатуры секретов и опасные конструкции. Это не полный SAST, аудит зависимостей или Git-истории. Код и секреты не отправляются AI-провайдеру.')


def router(session):
    routes=APIRouter(prefix='/api/workbench')

    async def access(auth, owner, repo, write=False):
        name=owner+'/'+repo
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',name):
            raise HTTPException(422,'Некорректный репозиторий')
        repository=await auth[1].repo(name)
        if write and not repository.get('permissions',{}).get('push'):
            raise HTTPException(403,'Нужны права записи')
        return name

    @routes.get('/repos/{owner}/{repo}/pulls/{number}')
    async def collaboration(owner:str,repo:str,number:int,auth=Depends(session)):
        name=await access(auth,owner,repo);client=auth[1]
        pull=await client.pull(name,number);sha=pull['head']['sha']
        unavailable=object()
        async def read(path):
            try:
                return await client.request('GET',f'/repos/{name}/'+path,params={'page':1,'limit':50})
            except HTTPException as exc:
                if exc.status_code==403:
                    return unavailable
                raise
        reviews,comments,checks=await asyncio.gather(
            read(f'pulls/{number}/reviews'),read(f'issues/{number}/comments'),read(f'commits/{sha}/status'))
        warnings=[]
        if reviews is unavailable:
            warnings.append('Ревью недоступны для текущего токена или прав проекта.');reviews=[]
        if comments is unavailable:
            warnings.append('Комментарии недоступны. Для чтения issues токену Gitea нужен read:issue; для публикации — write:issue.');comments=[]
        if checks is unavailable:
            warnings.append('Статусы CI недоступны для текущего токена. Успешная проверка не подтверждена.');checks={}
        reviews=reviews or [];comments=comments or []
        checks=checks or {};checks['statuses']=checks.get('statuses') or []
        if (await client.pull(name,number))['head']['sha']!=sha:
            raise HTTPException(409,'PR изменился. Обновите данные перед ревью.')
        return dict(sha=sha,reviews=reviews,comments=comments,checks=checks,warnings=warnings,
                    truncated=len(reviews)>=50 or len(comments)>=50 or len(checks.get('statuses',[]))>=50)

    @routes.get('/repos/{owner}/{repo}/issues')
    async def issues(owner:str,repo:str,state:Literal['open','closed','all']='open',page:int=Query(default=1,ge=1,le=10000),auth=Depends(session)):
        name=await access(auth,owner,repo)
        try:
            return await auth[1].request('GET',f'/repos/{name}/issues',params={'type':'issues','state':state,'page':page,'limit':30})
        except HTTPException as exc:
            if exc.status_code==403:
                raise HTTPException(403,'Нет доступа к issues. Проверьте права проекта и read:issue у токена Gitea; для публикации нужен write:issue.') from None
            raise

    @routes.post('/repos/{owner}/{repo}/issues',status_code=201)
    async def create_issue(owner:str,repo:str,data:IssueInput,auth=Depends(session)):
        name=await access(auth,owner,repo,write=True)
        if redact(data.title)!=data.title or redact(data.body)!=data.body:
            raise HTTPException(422,'Удалите секреты из описания перед публикацией')
        result=await auth[1].request('POST',f'/repos/{name}/issues',json=data.model_dump())
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'issue.created',detail=name+'#'+str(result['number']))
        return result

    @routes.patch('/repos/{owner}/{repo}/issues/{number}')
    async def issue_state(owner:str,repo:str,number:int,data:IssueState,auth=Depends(session)):
        name=await access(auth,owner,repo,write=True)
        issue=await auth[1].request('GET',f'/repos/{name}/issues/{number}')
        if issue.get('pull_request'):
            raise HTTPException(422,'Изменяйте состояние pull request через ревью')
        result=await auth[1].request('PATCH',f'/repos/{name}/issues/{number}',json=data.model_dump())
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'issue.'+data.state,detail=name+'#'+str(number))
        return result

    @routes.post('/repos/{owner}/{repo}/pulls/{number}/reviews',status_code=201)
    async def review(owner:str,repo:str,number:int,data:Review,auth=Depends(session)):
        name=await access(auth,owner,repo,write=True)
        pull=await auth[1].pull(name,number)
        if pull['head']['sha']!=data.expected_sha or pull['state']!='open':
            raise HTTPException(409,'PR закрыт или изменился. Обновите его перед отправкой ревью.')
        if redact(data.body)!=data.body:
            raise HTTPException(422,'Текст может содержать секрет. Удалите его перед публикацией.')
        result=await auth[1].request('POST',f'/repos/{name}/pulls/{number}/reviews',json={
            'commit_id':data.expected_sha,'event':'APPROVED' if data.event=='APPROVE' else data.event,'body':data.body})
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'pull.reviewed',detail=f'{name}#{number} {data.event} {data.expected_sha}')
        return result

    @routes.get('/repos/{owner}/{repo}/security')
    async def security_latest(owner:str,repo:str,branch:str=Query(min_length=1,max_length=200),auth=Depends(session)):
        name=await access(auth,owner,repo)
        head=await auth[1].request('GET',f'/repos/{name}/branches/{quote(branch,safe="")}')
        with db.connection() as conn:
            row=conn.execute('SELECT id,source_sha,result,created_at FROM security_scans WHERE user_id=%s AND repo=%s AND branch=%s ORDER BY created_at DESC LIMIT 1',
                             (auth[0]['id'],name,branch)).fetchone()
        return dict(current_sha=head['commit']['id'],scan=row,stale=bool(row and row['source_sha']!=head['commit']['id']))

    @routes.post('/repos/{owner}/{repo}/security',status_code=201)
    async def scan(owner:str,repo:str,data:Scan,auth=Depends(session)):
        name=await access(auth,owner,repo)
        head=await auth[1].request('GET',f'/repos/{name}/branches/{quote(data.branch,safe="")}')
        if head['commit']['id']!=data.expected_sha:
            raise HTTPException(409,'Ветка изменилась. Обновите SHA перед проверкой.')
        # Per-user limiter prevents repeated expensive repository traversal.
        with db.connection() as conn:
            conn.execute('DELETE FROM auth_limits WHERE expires_at<now()')
            limit=conn.execute("INSERT INTO auth_limits(key,hits,expires_at) VALUES(%s,1,now()+interval '60 seconds') ON CONFLICT(key) DO UPDATE SET hits=least(auth_limits.hits+1,7) RETURNING hits",('source-scan:'+str(auth[0]['id']),)).fetchone()
        if limit['hits']>6:
            raise HTTPException(429,'Слишком много проверок. Повторите через минуту.')
        try:
            async with asyncio.timeout(75):
                async with SCAN_SLOTS:
                    result=await scan_source(auth[1],name,data.expected_sha)
        except TimeoutError:
            raise HTTPException(504,'Проверка превысила лимит времени; результат не засчитан') from None
        # Recheck permission after the potentially lengthy traversal.
        await access(auth,owner,repo)
        scan_id=uuid.uuid4()
        with db.connection() as conn:
            row=conn.execute('INSERT INTO security_scans(id,user_id,repo,branch,source_sha,result) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id,source_sha,result,created_at',
                             (scan_id,auth[0]['id'],name,data.branch,data.expected_sha,Jsonb(result))).fetchone()
            db.audit(conn,auth[0]['id'],'security.scanned',detail=name+' '+data.expected_sha)
        return row
    return routes
