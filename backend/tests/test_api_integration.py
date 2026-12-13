"""Real PostgreSQL + Gitea checks in a disposable PostgreSQL schema.

Run scripts/integration_seed.py first, then RUN_INTEGRATION=1 pytest.
No provider call, no access to repositories outside the generated fixture.
"""
import concurrent.futures
import hashlib
import hmac
import json
import os
from pathlib import Path
import uuid

import httpx
import psycopg
from psycopg.conninfo import make_conninfo
import pytest
from fastapi.testclient import TestClient

from mango import db
from mango.config import settings
from mango.main import app

pytestmark=pytest.mark.skipif(os.getenv('RUN_INTEGRATION')!='1',reason='Requires isolated real Gitea/PostgreSQL fixture')
ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture(scope='module')
def environment():
    values=dict(line.split('=',1) for line in (ROOT/'.env').read_text().splitlines() if line and not line.startswith('#') and '=' in line)
    original=settings.__dict__.copy()
    base='postgresql://mango:'+values['MANGO_DB_PASSWORD']+'@localhost:5548/mango'
    schema='test_'+uuid.uuid4().hex
    with psycopg.connect(base) as conn:
        conn.execute('CREATE SCHEMA '+schema)
    settings.database_url=make_conninfo(base,options='-c search_path='+schema)
    settings.gitea_url='http://localhost:3300'
    settings.secret_key=values['SECRET_KEY']; settings.worker_token=values['WORKER_TOKEN'];settings.webhook_secret=values['WEBHOOK_SECRET']
    settings.user_budget=10; settings.org_budget=50;settings.max_parallel=2
    fixture=json.loads((ROOT/'.runtime/integration.json').read_text())
    yield fixture
    with psycopg.connect(base) as conn:
        conn.execute('DROP SCHEMA '+schema+' CASCADE')
    settings.__dict__.update(original)


@pytest.fixture
def client(environment):
    with TestClient(app) as c:
        r=c.post('/api/session',json={'token':environment['owner']['token']},headers={'X-Mango-Request':'1'})
        assert r.status_code==200,r.text
        yield c
    with db.connection() as conn:
        conn.execute('TRUNCATE tasks,budgets,audit,deliveries,workers,sessions,auth_limits,repository_imports RESTART IDENTITY')


def create(c,env,**kw):
    data=dict(repo=env['repo'],branch='main',kind='question',prompt='Explain app.py',files=['app.py'],budget=.1)
    data.update(kw)
    return c.post('/api/tasks',json=data,headers={'X-Mango-Request':'1'})


def claim(c):
    return c.post('/internal/claim',json={'worker':'integration'},headers={'Authorization':'Bearer '+settings.worker_token}).json()['task']


def worker_headers(task):
    return {'Authorization':'Bearer '+settings.worker_token,'X-Task-Lease':task['lease_token']}


def test_login_lists_only_accessible_repos(client,environment):
    response=client.get('/api/repos')
    assert response.status_code==200
    assert environment['repo'] in [r['full_name'] for r in response.json()]
    cookie=client.cookies.get('mango_session')
    assert cookie and environment['owner']['token'] not in cookie
    assert client.post('/api/tasks',json={}).status_code==403


def test_ai_workflow_and_rules_round_trip_through_real_queue(client,environment):
    response=create(client,environment,workflow='plan',project_rules=['AGENTS.md'])
    assert response.status_code==201,response.text
    queued=response.json()
    assert queued['workflow']=='plan' and queued['project_rules']==['AGENTS.md']
    assert client.get('/api/tasks/'+queued['id']).json()['workflow']=='plan'
    task=claim(client)
    rules=client.post('/internal/tasks/'+task['id']+'/gitea',headers=worker_headers(task),
                      json={'op':'file','args':[environment['repo'],'AGENTS.md',task['source_sha']]})
    assert rules.status_code==200,rules.text
    assert rules.json()['value']=='Keep changes small and explain validation.\n'
    assert create(client,environment,kind='fix',workflow='plan').status_code==422
    assert create(client,environment,project_rules=['AGENTS.md','AGENTS.md']).status_code==422


def test_operator_metrics_requires_worker_credential(client, environment):
    assert client.get('/internal/metrics').status_code == 401
    create(client, environment)
    response=client.get('/internal/metrics',headers={'Authorization':'Bearer '+settings.worker_token})
    assert response.status_code==200
    assert 'mango_tasks{state="queued"} 1' in response.text
    assert environment['owner']['token'] not in response.text


def test_artifacts_are_download_only_and_owner_scoped(client,environment):
    import base64
    from psycopg.types.json import Jsonb
    task=create(client,environment).json()
    with db.connection() as conn:
        conn.execute('UPDATE tasks SET result=%s WHERE id=%s',
                     (Jsonb({'ci':{'artifacts':[{'name':'report.html','size':4,'base64':base64.b64encode(b'test').decode()}]}}),task['id']))
    path='/api/tasks/'+task['id']+'/artifacts/0'
    response=client.get(path)
    assert response.status_code==200 and response.content==b'test'
    assert response.headers['content-disposition'].startswith('attachment;')
    assert response.headers['x-content-type-options']=='nosniff'
    assert client.get(path[:-1]+'-1').status_code==404
    client.post('/api/session',json={'token':environment['outsider']['token']},headers={'X-Mango-Request':'1'})
    assert client.get(path).status_code==404


def test_task_owner_isolation(client,environment):
    task=create(client,environment).json()
    client.post('/api/session',json={'token':environment['outsider']['token']},headers={'X-Mango-Request':'1'})
    assert client.get('/api/tasks/'+task['id']).status_code==404
    assert client.get('/api/tasks').json()==[]
    assert client.get('/api/audit').json()[0]['action']=='session.created'


def test_revocation_before_claim(client,environment):
    reader=environment['reader']
    client.post('/api/session',json={'token':reader['token']},headers={'X-Mango-Request':'1'})
    response=create(client,environment);assert response.status_code==201,response.text
    url='http://localhost:3300/api/v1/repos/'+environment['repo']+'/collaborators/'+reader['login']
    headers={'Authorization':'token '+environment['owner']['token']}
    try:
        assert httpx.delete(url,headers=headers).status_code==204
        assert claim(client) is None
        assert client.get('/api/tasks/'+response.json()['id']).status_code==403
        with db.connection() as conn:
            assert conn.execute('SELECT state FROM tasks').fetchone()['state']=='failed'
    finally:
        httpx.put(url,headers=headers,json={'permission':'read'}).raise_for_status()


def test_webhook_signature_and_idempotency(client,environment):
    task=create(client,environment).json()
    body=json.dumps({'repository':{'full_name':environment['repo']},'ref':'refs/heads/main','after':'a'*40}).encode()
    headers={'X-Gitea-Delivery':str(uuid.uuid4()),'X-Gitea-Signature':hmac.new(settings.webhook_secret.encode(),body,hashlib.sha256).hexdigest()}
    assert client.post('/hooks/gitea',content=body).status_code==401
    assert client.post('/hooks/gitea',content=body,headers=headers).json()=={'duplicate':False}
    assert client.post('/hooks/gitea',content=body,headers=headers).json()=={'duplicate':True}
    assert client.get('/api/tasks/'+task['id']).json()['stale'] is True


@pytest.mark.parametrize('kind', ['question', 'ci'])
def test_cancel_fences_worker(client,environment,kind):
    response=create(client,environment,kind=kind,**({'ci_command':['python','app.py']} if kind=='ci' else {}));assert response.status_code==201,response.text
    task=claim(client);assert task
    client.post('/api/tasks/'+task['id']+'/cancel',headers={'X-Mango-Request':'1'}).raise_for_status()
    assert client.post('/internal/tasks/'+task['id']+'/heartbeat',headers=worker_headers(task)).status_code==409
    assert client.get('/api/tasks/'+task['id']).json()['state']=='cancelled'
    with db.connection() as conn:
        rows=conn.execute('SELECT reserved,spent FROM budgets').fetchall()
        assert all(float(row['reserved'])==0 and float(row['spent'])==(0 if kind=='ci' else .1) for row in rows)


def test_lost_worker_times_out_without_repeating_model_call(client,environment):
    create(client,environment)
    task=claim(client)
    with db.connection() as conn:
        conn.execute("UPDATE tasks SET lease_until=now()-interval '1 minute'")
    assert claim(client) is None
    assert client.get('/api/tasks/'+task['id']).json()['state']=='timed_out'


def test_ci_recovery_invalidates_old_lease(client,environment):
    create(client,environment,kind='ci',ci_command=['python','app.py'])
    old=claim(client)
    with db.connection() as conn:
        conn.execute("UPDATE tasks SET lease_until=now()-interval '1 minute'")
    new=claim(client)
    assert old['id']==new['id'] and old['lease_token']!=new['lease_token']
    assert client.post('/internal/tasks/'+old['id']+'/heartbeat',headers=worker_headers(old)).status_code==409
    with db.connection() as conn:
        conn.execute("UPDATE tasks SET lease_until=now()-interval '1 minute'")
    assert claim(client) is None
    with db.connection() as conn:
        assert all(float(row['reserved'])==0 and float(row['spent'])==0 for row in conn.execute('SELECT reserved,spent FROM budgets').fetchall())


def test_claim_concurrency(client,environment):
    for _ in range(4):
        assert create(client,environment).status_code==201
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        tasks=list(pool.map(db.claim,['w'+str(i) for i in range(6)]))
    taken=[t for t in tasks if t]
    assert len(taken)==2 and len({t['id'] for t in taken})==2


def test_transactional_budget_limit(client,environment):
    settings.org_budget=.15
    try:
        assert create(client,environment).status_code==201
        assert create(client,environment).status_code==429
        with db.connection() as conn:
            rows=conn.execute('SELECT reserved FROM budgets').fetchall()
            assert all(float(r['reserved'])==.1 for r in rows)
    finally:
        settings.org_budget=50


def test_broker_scope_and_no_credentials(client,environment):
    create(client,environment)
    task=claim(client)
    assert 'token' not in task
    path='/internal/tasks/'+task['id']+'/gitea';headers=worker_headers(task)
    assert client.post(path,headers=headers,json={'op':'request','args':['GET','/admin/users']}).status_code==403
    assert client.post(path,headers=headers,json={'op':'file','args':[environment['repo'],'.env',task['source_sha']]}).status_code==403
    result=client.post(path,headers=headers,json={'op':'file','args':[environment['repo'],'app.py',task['source_sha']]})
    assert result.status_code==200,result.text
    assert 'Mango' in result.json()['value']
    assert client.post(path,headers=headers,json={'op':'request','args':['POST','/repos/'+environment['repo']+'/branches'],'kwargs':{'json':{'new_branch_name':'main','old_ref_name':task['source_sha']}}}).status_code==403


def test_unknown_usage_not_zero(client,environment):
    create(client,environment)
    task=claim(client)
    r=client.post('/internal/tasks/'+task['id']+'/finish',headers=worker_headers(task),json={'state':'succeeded','result':{'text':'No model used in this test','usage':None,'estimated_cost_usd':None}})
    assert r.status_code==200,r.text
    public=client.get('/api/tasks/'+task['id']).json()
    assert public['usage'] is None and public['estimated_cost'] is None
    with db.connection() as conn:
        assert all(float(r['spent'])==.1 for r in conn.execute('SELECT spent FROM budgets').fetchall())


def test_queued_state_survives_new_connection(client,environment):
    task=create(client,environment).json()
    db.migrate()
    assert client.get('/api/tasks/'+task['id']).json()['state']=='queued'
    assert claim(client)['id']==task['id']


def test_stale_sha_cannot_publish_result(client,environment):
    create(client,environment)
    task=claim(client)
    with db.connection() as conn:
        conn.execute('UPDATE tasks SET source_sha=%s WHERE id=%s',('f'*40,task['id']))
    response=client.post('/internal/tasks/'+task['id']+'/finish',headers=worker_headers(task),json={'state':'succeeded','result':{'text':'must not publish'}})
    assert response.status_code==409
    public=client.get('/api/tasks/'+task['id']).json()
    assert public['state']=='failed' and public['result'] is None


def test_budget_reservation_race(client,environment):
    settings.org_budget=.15
    try:
        with db.connection() as conn:
            stored=conn.execute('SELECT * FROM sessions LIMIT 1').fetchone()
        def reserve(_):
            try:
                return db.enqueue({'id':stored['user_id'],'login':stored['login']},stored['token'],environment['repo'],'f'*40,{'branch':'main','kind':'question','budget':.1})
            except Exception as exc:
                return getattr(exc,'status_code',type(exc).__name__)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(reserve,range(5)))
        assert sum(isinstance(r,str) and len(r)==36 for r in results)==1
        assert results.count(429)==4
    finally:
        settings.org_budget=50


def test_snapshot_scope_and_new_file_publication(client, environment):
    import asyncio
    from mango.execution import execute_task
    from mango.worker import BrokerGitea
    response=create(client,environment,kind='fix',new_files=['test_added.py'])
    assert response.status_code==201,response.text
    claimed=claim(client)
    endpoint='/internal/tasks/'+claimed['id']+'/gitea'
    headers=worker_headers(claimed)
    snap=client.post(endpoint,headers=headers,json={'op':'snapshot','args':[environment['repo'],claimed['source_sha']]})
    assert snap.status_code==200,snap.text
    assert 'app.py' in snap.json()['value']
    assert len(snap.json()['value'])>1
    assert client.post(endpoint,headers=headers,json={'op':'snapshot','args':[environment['repo'],'f'*40]}).status_code in (403,409)
    class Model:
        async def complete(self,instruction,context):
            return {'text':json.dumps({'summary':'Integration new file','files':[{'path':'test_added.py','content':'assert 2 + 2 == 4\n'}]}),'usage':None,'estimated_cost_usd':None}
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver',headers={'Authorization':'Bearer '+settings.worker_token}) as broker:
            return await execute_task(claimed,BrokerGitea(broker,claimed['id'],claimed['lease_token']),Model())
    result=asyncio.run(run())
    assert result['pr_url'] and result['result_sha']!=claimed['source_sha']
    remote=httpx.get('http://localhost:3300/api/v1/repos/'+environment['repo']+'/contents/test_added.py',params={'ref':result['result_sha']},headers={'Authorization':'token '+environment['owner']['token']})
    assert remote.status_code==200
    assert remote.json()['path']=='test_added.py'


def test_handoff_and_acceptance_roundtrip_with_real_gitea(client,environment):
    headers={'Authorization':'token '+environment['owner']['token']}
    base='http://localhost:3300/api/v1/repos/'+environment['repo']
    head=httpx.get(base+'/branches/main',headers=headers).json()['commit']['id']
    import base64
    source=httpx.get(base+'/contents/app.py',params={'ref':head},headers=headers).json()
    content=base64.b64decode(source['content'])
    value={'format':'mango-task/v1','request_id':str(uuid.uuid4()),'project':{'repo':environment['repo'],'branch':'main','source_sha':head},
           'task':{'kind':'question','prompt':'Explain fixture','files':['app.py'],'budget':.1,'acceptance':[{'id':'reviewed','type':'manual','text':'Result reviewed'}]},
           'context':[{'path':'app.py','sha256':hashlib.sha256(content).hexdigest()}]}
    response=client.post('/api/handoffs',json=value,headers={'X-Mango-Request':'1'})
    assert response.status_code==201,response.text
    task=response.json();assert client.post('/api/handoffs',json=value,headers={'X-Mango-Request':'1'}).json()['id']==task['id']
    with db.connection() as conn: assert float(conn.execute('SELECT reserved FROM budgets WHERE subject=%s',('user:'+str(task['user_id']),)).fetchone()['reserved'])==.1
    assert db.finish(task['id'],'succeeded',result={'text':'Fixture result','result_sha':head,'estimated_cost':0})
    confirmation=client.post('/api/tasks/'+task['id']+'/acceptance',json={'criterion_id':'reviewed','revision':head},headers={'X-Mango-Request':'1'})
    assert confirmation.status_code==200,confirmation.text
    assert confirmation.json()['acceptance_status']['ready']
    exported=client.get('/api/tasks/'+task['id']+'/handoff').json()
    assert exported['project']['source_sha']==head and exported['historical']
