"""Durable migration jobs. Uncertain external writes are reconciled, never replayed."""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from . import db, oauth
from .gitea import Gitea

log = logging.getLogger(__name__)


def public(row):
    return {k: row[k] for k in ('id','name','state','created_at','updated_at','error','result')}


def owned(job_id, user_id):
    with db.connection() as conn:
        row = conn.execute('SELECT * FROM repository_imports WHERE id=%s AND user_id=%s', (job_id,user_id)).fetchone()
    if not row:
        raise HTTPException(404, 'Импорт не найден')
    return row


async def submit(data, auth):
    params = data.model_dump()
    name = data.name.lower()
    with db.connection() as conn:
        old = conn.execute('SELECT * FROM repository_imports WHERE user_id=%s AND name=%s', (auth[0]['id'],name)).fetchone()
    if old:
        if old['params'] != params:
            raise HTTPException(409, 'Для этого имени уже существует импорт с другими параметрами')
        return public(old)
    if await auth[1].request('GET', f'/repos/{auth[0]["login"]}/{name}', missing_ok=True):
        raise HTTPException(409, 'Репозиторий уже существует; импорт не изменяет существующие репозитории')
    with db.connection() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(%s)', (auth[0]['id'],))
        pending = conn.execute("SELECT count(*) n FROM repository_imports WHERE user_id=%s AND state IN ('queued','running','uncertain')", (auth[0]['id'],)).fetchone()['n']
        if pending >= 5:
            raise HTTPException(429, 'Завершите предыдущие импорты')
        row = conn.execute('''INSERT INTO repository_imports(id,user_id,login,name,params,token)
          VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(user_id,name) DO NOTHING RETURNING *''',
          (str(uuid.uuid4()),auth[0]['id'],auth[0]['login'],name,Jsonb(params),auth[2]['token'])).fetchone()
        if not row:
            row = conn.execute('SELECT * FROM repository_imports WHERE user_id=%s AND name=%s', (auth[0]['id'],name)).fetchone()
            if row['params'] != params:
                raise HTTPException(409, 'Параметры параллельного импорта отличаются')
        db.audit(conn, auth[0]['id'], 'repository.import.queued', detail=str(row['id']))
    return public(row)


async def protect(client, repo):
    branch = repo['default_branch']
    path = f'/repos/{repo["full_name"]}/branch_protections'
    existing = await client.request('GET', path+'/'+quote(branch,safe=''), missing_ok=True)
    values = {'branch_name':branch,'enable_push':False,'enable_force_push':False,
              'required_approvals':max(1,(existing or {}).get('required_approvals',0)),
              'enable_status_check':True,'status_check_contexts':sorted(set((existing or {}).get('status_check_contexts',[])+['mango/ci'])),
              'block_on_rejected_reviews':True}
    if existing and all(existing.get(k)==v for k,v in values.items() if k!='branch_name'):
        return
    await client.request('PATCH' if existing else 'POST', path+('/'+quote(branch,safe='') if existing else ''), json=values)


def finish(row, state, error=None, repo=None):
    with db.connection() as conn:
        return conn.execute('''UPDATE repository_imports SET state=%s,error=%s,result=%s,updated_at=now(),
          lease_until=NULL,token='' WHERE id=%s AND attempt IS NOT DISTINCT FROM %s RETURNING *''',
          (state,error,Jsonb({k:repo[k] for k in ('id','full_name','private','mirror','default_branch','html_url') if k in repo}) if repo else None,row['id'],row['attempt'])).fetchone()


async def reconcile(row, client, *, direct=None):
    repo = direct or await client.request('GET', f'/repos/{row["login"]}/{row["name"]}', missing_ok=True)
    if not repo:
        return None
    # No adoption or modification of a pre-existing/concurrently-created repository.
    source = lambda x: (x or '').rstrip('/').removesuffix('.git').lower()
    created = datetime.fromisoformat(repo['created_at'].replace('Z','+00:00'))
    if (not direct and (source(repo.get('original_url')) != source(row['params']['source']) or
                        not row['started_at'] or created < row['started_at']-timedelta(seconds=2))):
        return finish(row, 'uncertain', 'Найден репозиторий, принадлежность импорту не подтверждена. Нужна проверка владельца.')
    if not repo.get('private') or bool(repo.get('mirror')) != row['params']['mirror']:
        return finish(row, 'uncertain', 'Параметры полученного репозитория отличаются; автоматическое изменение запрещено.')
    if repo.get('empty') or not repo.get('default_branch'):
        return None
    if row['params']['require_ci'] and not repo['mirror']:
        await protect(client, repo)
    return finish(row, 'succeeded', repo=repo)


def claim():
    with db.connection() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(73201852)')
        conn.execute("UPDATE repository_imports SET state='uncertain',token='',error='Обработчик был прерван. Проверьте результат; автоматический повтор запрещён.',updated_at=now() WHERE state='running' AND lease_until<now()")
        if conn.execute("SELECT count(*) n FROM repository_imports WHERE state='running'").fetchone()['n'] >= 2:
            return None
        row = conn.execute("SELECT id FROM repository_imports WHERE state='queued' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not row:
            return None
        return conn.execute("UPDATE repository_imports SET state='running',started_at=now(),updated_at=now(),lease_until=now()+interval '360 seconds',attempt=%s WHERE id=%s RETURNING *", (str(uuid.uuid4()),row['id'])).fetchone()


async def run_once():
    row = await asyncio.to_thread(claim)
    if not row:
        return False
    try:
        client = Gitea(await oauth.task_token(row['token'],row['user_id']))
        # Recheck before sending the sole side-effecting request.
        if await client.request('GET', f'/repos/{row["login"]}/{row["name"]}', missing_ok=True):
            finish(row,'failed','Имя уже занято. Существующий репозиторий не изменён.')
            return True
        p = row['params']
        repo = await client.request('POST','/repos/migrate',timeout=300,json={
            'clone_addr':p['source'],'repo_name':row['name'],'repo_owner':row['login'],
            'description':p['description'],'private':True,'mirror':p['mirror'],'service':'git',
            'issues':False,'pull_requests':False,'wiki':False,'releases':False})
        if not await reconcile(row,client,direct=repo):
            finish(row,'uncertain','Импорт принят Gitea, но готовность репозитория ещё не подтверждена.')
    except HTTPException as exc:
        # A definite validation/auth rejection can be explicitly retried only if the target is absent.
        finish(row, 'failed' if exc.status_code in (400,403,409,422) else 'uncertain',
               f'Gitea вернула HTTP {exc.status_code}. Проверьте результат операции.')
    except (httpx.HTTPError, asyncio.CancelledError):
        finish(row,'uncertain','Связь прервана. Результат неизвестен; сначала проверьте репозиторий.')
        if asyncio.current_task().cancelling():
            raise
    except Exception:
        finish(row,'uncertain','Не удалось подтвердить завершение импорта. Требуется проверка результата.')
        log.error('Import verification failed: job=%s',row['id'])
    return True


async def loop():
    while True:
        try:
            worked = await run_once()
            await asyncio.sleep(0.1 if worked else 2)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.error('Import scheduler unavailable')
            await asyncio.sleep(5)
