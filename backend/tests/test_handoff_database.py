"""Transport and acceptance with real isolated PostgreSQL; Gitea is substituted."""
import hashlib
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

from cryptography.fernet import Fernet
import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest
from fastapi.testclient import TestClient
from mango import db
from mango.config import settings
from mango.main import app, session
from mango.security import encrypt
from test_execution import FakeGitea, SHA

URL=os.getenv('MANGO_CODE_TEST_DATABASE_URL','')
pytestmark=pytest.mark.skipif(not URL,reason='Requires explicit disposable local PostgreSQL database')
HEADERS={'X-Mango-Request':'1'}

@pytest.fixture
def environment():
    info=conninfo_to_dict(URL)
    assert info.get('host') in ('127.0.0.1','localhost','::1') and info.get('dbname','').endswith('_test')
    schema='handoff_test_'+uuid.uuid4().hex
    old=settings.__dict__.copy();overrides=app.dependency_overrides.copy()
    with psycopg.connect(URL) as conn: conn.execute('CREATE SCHEMA '+schema)
    settings.database_url=make_conninfo(URL,options='-c search_path='+schema)
    settings.secret_key=Fernet.generate_key().decode()
    settings.worker_token='fixture-worker-'+uuid.uuid4().hex
    settings.webhook_secret='fixture-webhook-'+uuid.uuid4().hex
    git=FakeGitea();owner={'id':1,'login':'fixture'}
    async def auth(): return owner,git,{'token':encrypt('fixture-token')}
    app.dependency_overrides[session]=auth
    try:
        with TestClient(app) as client: yield client,git,owner
    finally:
        app.dependency_overrides.clear();app.dependency_overrides.update(overrides);settings.__dict__.update(old)
        with psycopg.connect(URL) as conn: conn.execute('DROP SCHEMA '+schema+' CASCADE')


def envelope():
    return {'format':'mango-task/v1','request_id':str(uuid.uuid4()),'project':{'repo':'owner/repo','branch':'main','source_sha':SHA},
            'task':{'kind':'question','prompt':'Explain app','files':['app.py'],'budget':.1,'acceptance':[{'id':'ui','type':'manual','text':'Result checked'}]},
            'context':[{'path':'app.py','sha256':hashlib.sha256(b"print('old')\n").hexdigest()}],
            'conversation':[{'role':'assistant','text':'Historical answer; not verification'}]}


def test_handoff_retry_after_head_changes_reserves_budget_once_and_conflicts_are_rejected(environment):
    client,git,_=environment;value=envelope()
    response=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert response.status_code==201,response.text
    task=response.json();git.head='b'*40
    async def no_read(*args): pytest.fail('A committed retry must not fetch obsolete source files')
    git.file=no_read
    replay=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert replay.status_code==201 and replay.json()['id']==task['id']
    value['task']['prompt']='Different work'
    assert client.post('/api/handoffs',json=value,headers=HEADERS).status_code==409
    with db.connection() as conn:
        assert conn.execute('SELECT count(*) AS n FROM tasks').fetchone()['n']==1
        assert float(conn.execute("SELECT reserved FROM budgets WHERE subject='user:1'").fetchone()['reserved'])==.1


def test_handoff_rejects_mismatched_context_or_commit_without_queueing(environment):
    client,git,_=environment;value=envelope();value['context'][0]['sha256']='0'*64
    assert client.post('/api/handoffs',json=value,headers=HEADERS).status_code==409
    value=envelope();git.head='b'*40
    assert client.post('/api/handoffs',json=value,headers=HEADERS).status_code==409
    with db.connection() as conn: assert conn.execute('SELECT count(*) AS n FROM tasks').fetchone()['n']==0


def test_acceptance_export_ownership_and_changed_branch(environment):
    client,git,owner=environment;value=envelope();response=client.post('/api/handoffs',json=value,headers=HEADERS);assert response.status_code==201,response.text
    task_id=response.json()['id'];uri='/api/tasks/'+task_id
    payload={'criterion_id':'ui','revision':SHA}
    assert client.post(uri+'/acceptance',json=payload,headers=HEADERS).status_code==409
    assert db.finish(task_id,'succeeded',result={'result_sha':SHA,'text':'Answer','estimated_cost':.01})
    git.head='b'*40
    assert client.post(uri+'/acceptance',json=payload,headers=HEADERS).status_code==409
    git.head=SHA
    confirmed=client.post(uri+'/acceptance',json=payload,headers=HEADERS)
    assert confirmed.status_code==200,confirmed.text
    assert confirmed.json()['acceptance_status']['ready']
    exported=client.get(uri+'/handoff').json()
    assert exported['historical'] and exported['format']=='mango-result/v1' and exported['project']['source_sha']==SHA
    owner['id']=2
    assert client.get(uri+'/handoff').status_code==404
    assert client.post(uri+'/acceptance',json=payload,headers=HEADERS).status_code==404


def test_concurrent_idempotent_requests_cannot_reserve_budget_twice(environment):
    _,_,owner=environment
    params={'request_id':str(uuid.uuid4()),'_request_hash':'same-fingerprint','branch':'main','kind':'question','budget':.1}
    def enqueue(_): return db.enqueue(owner,encrypt('fixture-token'),'owner/repo',SHA,params)
    with ThreadPoolExecutor(max_workers=2) as executor: results=list(executor.map(enqueue,range(2)))
    assert results[0]==results[1]
    with db.connection() as conn:
        assert conn.execute('SELECT count(*) AS n FROM tasks').fetchone()['n']==1
        assert float(conn.execute("SELECT reserved FROM budgets WHERE subject='user:1'").fetchone()['reserved'])==.1


def test_review_acceptance_follows_pull_head_instead_of_target_branch(environment):
    client,git,owner=environment
    task_id=db.enqueue(owner,encrypt('fixture-token'),'owner/repo',SHA,{'branch':'main','kind':'review','pr_number':7,'budget':.1,'acceptance':[{'id':'review','type':'manual','text':'Review checked'}]})
    assert db.finish(task_id,'succeeded',result={'text':'Review','estimated_cost':.01})
    git.head='b'*40  # The target branch differs from the reviewed pull head.
    async def pull(repo,number):
        assert repo=='owner/repo' and number==7
        return {'head':{'sha':SHA}}
    git.pull=pull
    response=client.post('/api/tasks/'+task_id+'/acceptance',json={'criterion_id':'review','revision':SHA},headers=HEADERS)
    assert response.status_code==200,response.text
    assert response.json()['acceptance_status']['ready']
    async def changed_pull(repo,number): return {'head':{'sha':'c'*40}}
    git.pull=changed_pull
    assert client.post('/api/tasks/'+task_id+'/acceptance',json={'criterion_id':'review','revision':SHA},headers=HEADERS).status_code==409


def test_handoff_retry_fingerprint_does_not_depend_on_rotated_session_token(environment):
    client,git,_=environment;value=envelope()
    value['conversation']=[{'role':'user','text':'Previous connection: '+git.token}]
    response=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert response.status_code==201,response.text
    git.token='new-fixture-session-token'
    retry=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert retry.status_code==201,retry.text
    assert retry.json()['id']==response.json()['id']
    value['conversation'][0]['text']='Different context'
    assert client.post('/api/handoffs',json=value,headers=HEADERS).status_code==409
    with db.connection() as conn:
        task=conn.execute('SELECT params FROM tasks WHERE id=%s',(response.json()['id'],)).fetchone()
        assert 'private-token-value' not in str(task['params'])
        assert '[REDACTED]' in task['params']['conversation'][0]['text']


def test_handoff_retry_preserves_legacy_fingerprint_contract(environment):
    from psycopg.types.json import Jsonb
    from mango.main import NewTask
    from mango.workflow_contracts import request_hash
    client,_,_=environment;value=envelope()
    response=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert response.status_code==201,response.text
    task=NewTask.model_validate({**value['task'],'repo':value['project']['repo'],'branch':value['project']['branch'],'expected_source_sha':SHA,'request_id':value['request_id']})
    with db.connection() as conn:
        params=conn.execute('SELECT params FROM tasks WHERE id=%s',(response.json()['id'],)).fetchone()['params']
        context={key:params[key] for key in ('conversation','handoff_plan','handoff_context')}
        params['_request_hash']=request_hash(task.model_dump(mode='json'),context)
        params.pop('_request_hash_version')
        conn.execute('UPDATE tasks SET params=%s WHERE id=%s',(Jsonb(params),response.json()['id']))
    retry=client.post('/api/handoffs',json=value,headers=HEADERS)
    assert retry.status_code==201 and retry.json()['id']==response.json()['id']

def test_free_local_request_is_bound_to_provider(environment, monkeypatch):
    client, _, _ = environment
    local = envelope()
    local['task'].pop('budget')
    monkeypatch.setenv('MODEL_PROVIDER','openai')
    assert client.post('/api/handoffs',json=local,headers=HEADERS).status_code==422
    monkeypatch.setenv('MODEL_PROVIDER','local')
    reply=client.post('/api/handoffs',json=local,headers=HEADERS)
    assert reply.status_code==201,reply.text
    db.migrate()
    with db.connection() as conn:
        assert conn.execute('SELECT budget FROM tasks WHERE id=%s',(local['request_id'],)).fetchone()['budget']==0
        assert all(row['reserved']==0 for row in conn.execute('SELECT reserved FROM budgets'))
