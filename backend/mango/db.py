import secrets
import uuid
from pathlib import Path
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import HTTPException
from .config import settings


@contextmanager
def connection():
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


def migrate():
    with connection() as conn:
        conn.execute(Path(__file__).with_name('schema.sql').read_text())


def audit(conn, user_id, action, task_id=None, detail=''):
    conn.execute('INSERT INTO audit(user_id,action,task_id,detail) VALUES(%s,%s,%s,%s)', (user_id, action, task_id, detail))


def subjects(task):
    return sorted(['user:' + str(task['user_id']), 'org:' + task['org']])


def enqueue(user, token, repo, sha, params):
    task_id = str(params.get('request_id') or uuid.uuid4())
    task = dict(id=task_id, user_id=user['id'], org=repo.split('/')[0])
    with connection() as conn:
        if params.get('request_id'):
            conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (task_id,))
            previous = conn.execute('SELECT * FROM tasks WHERE id=%s', (task_id,)).fetchone()
            if previous:
                if previous['user_id'] != user['id'] or previous['params'].get('_request_hash') != params.get('_request_hash'):
                    raise HTTPException(409, 'Идентификатор запроса уже использован')
                return task_id
        for subject in subjects(task):
            conn.execute('INSERT INTO budgets(subject) VALUES(%s) ON CONFLICT DO NOTHING', (subject,))
            row = conn.execute('SELECT * FROM budgets WHERE subject=%s FOR UPDATE', (subject,)).fetchone()
            limit = settings.user_budget if subject.startswith('user:') else settings.org_budget
            if float(row['spent'] + row['reserved']) + params['budget'] > limit:
                raise HTTPException(429, 'Бюджет исчерпан')
            conn.execute('UPDATE budgets SET reserved=reserved+%s WHERE subject=%s', (params['budget'], subject))
        pending = conn.execute("SELECT count(*) AS n FROM tasks WHERE user_id=%s AND state IN ('queued','running')", (user['id'],)).fetchone()['n']
        if pending >= 20:
            raise HTTPException(429, 'Слишком много ожидающих задач')
        conn.execute('INSERT INTO tasks(id,user_id,login,token,org,repo,branch,source_sha,kind,params,budget) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                     (task_id, user['id'], user['login'], token, task['org'], repo, params['branch'], sha, params['kind'], Jsonb(params), params['budget']))
        audit(conn, user['id'], 'task.queued', task_id)
    return task_id


def settle(conn, task, cost=None):
    if task['settled']:
        return
    # CI never calls a model, including cancellation/lease expiry before worker completion.
    # Unknown external model spend still consumes the reservation conservatively.
    if task['kind'] == 'ci':
        charge = 0
    elif cost is None and task['started_at']:
        charge = task['budget']
    else:
        charge = cost or 0
    for subject in subjects(task):
        conn.execute('UPDATE budgets SET reserved=reserved-%s, spent=spent+%s WHERE subject=%s', (task['budget'], charge, subject))
    conn.execute('UPDATE tasks SET settled=true WHERE id=%s', (task['id'],))


def finish(task_id, state, *, lease=None, result=None, error=None):
    with connection() as conn:
        task = conn.execute('SELECT * FROM tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if not task or task['state'] not in ('queued','running'):
            return False
        if lease and (task['lease_token'] != lease or task['state'] != 'running'):
            return False
        usage = (result or {}).get('usage')
        cost = 0 if task['kind'] == 'ci' else (result or {}).get('estimated_cost')
        conn.execute('UPDATE tasks SET state=%s,result=%s,error=%s,usage=%s,estimated_cost=%s,finished_at=now(),progress=100,token=%s WHERE id=%s',
                     (state, Jsonb(result) if result else None, error, Jsonb(usage) if usage else None, cost, '', task_id))
        settle(conn, task, cost)
        audit(conn, task['user_id'], 'task.'+state, task_id)
        return True


def claim(worker):
    with connection() as conn:
        # A short scheduler lock makes the global concurrency check and claim atomic.
        conn.execute('SELECT pg_advisory_xact_lock(73201851)')
        conn.execute('INSERT INTO workers(id) VALUES(%s) ON CONFLICT(id) DO UPDATE SET last_seen=now()', (worker,))
        expired = conn.execute("SELECT * FROM tasks WHERE state='running' AND (lease_until<now() OR started_at < now() - make_interval(secs => %s)) FOR UPDATE", (settings.task_timeout,)).fetchall()
        for task in expired:
            # Reads can be retried once. Publication tasks never retry automatically after an uncertain side effect.
            retry = task['kind'] == 'ci' and task['attempts'] < 2
            if retry:
                conn.execute("UPDATE tasks SET state='queued',lease_token=NULL,lease_until=NULL,worker=NULL WHERE id=%s", (task['id'],))
                audit(conn, task['user_id'], 'task.requeued', task['id'])
            else:
                conn.execute("UPDATE tasks SET state='timed_out',error='Worker lease expired',finished_at=now(),estimated_cost=%s,token='' WHERE id=%s", (0 if task['kind'] == 'ci' else None, task['id']))
                settle(conn, task)
                audit(conn, task['user_id'], 'task.timed_out', task['id'])
        count = conn.execute("SELECT count(*) AS n FROM tasks WHERE state='running'").fetchone()['n']
        if count >= settings.max_parallel:
            return None
        task = conn.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not task:
            return None
        lease = secrets.token_urlsafe(32)
        return conn.execute("UPDATE tasks SET state='running',attempts=attempts+1,started_at=now(),lease_until=now()+make_interval(secs => %s),lease_token=%s,worker=%s,progress=10 WHERE id=%s RETURNING *",
                            (settings.lease_seconds, lease, worker, task['id'])).fetchone()


def public_task(task):
    from .public_urls import public_result
    from .workflow_contracts import acceptance
    result = {k:v for k,v in task.items() if k not in ('token','lease_token','params','settled')}
    if 'result' in result:
        result['result']=public_result(result['result'])
    result.update({k:v for k,v in task['params'].items() if k in ('prompt','files','pr_number','ci_command','ci_runtime','parent_task_id','session_id','workflow','project_rules','acceptance','request_id')})
    result['acceptance_status'] = acceptance(task)
    result['logs'] = []
    return result


if __name__ == '__main__':
    migrate()
