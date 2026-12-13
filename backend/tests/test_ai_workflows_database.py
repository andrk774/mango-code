"""Real isolated PostgreSQL, API and worker; Gitea, model and sandbox are substitutes."""
import asyncio
import json
import os
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet
import psycopg
import httpx
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest
from fastapi.testclient import TestClient

from mango import db
from mango.config import settings
from mango.main import app, session
from mango.security import encrypt
from mango.worker import process_claim
from test_execution import FakeGitea, FakeProvider, SHA

URL = os.getenv('MANGO_CODE_TEST_DATABASE_URL', '')
pytestmark = pytest.mark.skipif(not URL, reason='Requires explicit disposable local PostgreSQL database')


@pytest.mark.parametrize('scenario', ['plan', 'setup_error', 'ci', 'ci_cancel', 'ci_expired', 'paid_cancel'])
def test_workflow_queue_result_and_budget_use_real_database(scenario):
    info = conninfo_to_dict(URL)
    assert info.get('host') in ('127.0.0.1', 'localhost', '::1') and info.get('dbname', '').endswith('_test')
    schema = 'ai_test_' + uuid.uuid4().hex
    old = settings.__dict__.copy()
    overrides = app.dependency_overrides.copy()
    with psycopg.connect(URL) as connection:
        connection.execute('CREATE SCHEMA ' + schema)
    settings.database_url = make_conninfo(URL, options='-c search_path=' + schema)
    settings.secret_key = Fernet.generate_key().decode()
    settings.worker_token = 'fixture-worker-' + uuid.uuid4().hex
    settings.webhook_secret = 'fixture-webhook-' + uuid.uuid4().hex
    git = FakeGitea()
    async def git_user():
        return {'id': 1, 'login': 'fixture'}
    git.user = git_user
    async def auth():
        return ({'id':1,'login':'fixture'}, git, {'token': encrypt('fixture-gitea-token')})
    app.dependency_overrides[session] = auth
    try:
        with TestClient(app) as client:
            data = dict(repo='owner/repo', branch='main', kind='question', workflow='plan',
                        prompt='Prepare a plan', files=['app.py'], project_rules=['AGENTS.md'], budget=.1)
            if scenario != 'plan':
                data.update(workflow='general', project_rules=[])
            if scenario.startswith('ci'):
                data.update(kind='ci', ci_command=['python', 'app.py'])
            created = client.post('/api/tasks', json=data, headers={'X-Mango-Request':'1'})
            assert created.status_code == 201, created.text
            queued = created.json()
            assert queued['workflow'] == data['workflow'] and queued['project_rules'] == data['project_rules'] and queued['source_sha'] == SHA
            claimed = db.claim('isolated-ai-fixture')
            task = {**claimed, **claimed['params']}
            class FixtureModel(FakeProvider):
                async def complete(self, *args):
                    return {**await super().complete(*args), 'estimated_cost_usd': .01}
            class FixtureSandbox:
                async def run(self, *args):
                    return {'passed': True, 'sha': SHA, 'exit_code': 0}
            model = FixtureModel(json.dumps({'title':'Plan','steps':['Inspect','Test'],'files':['app.py'],'checks':['pytest']})) if scenario == 'plan' else None
            async def run_worker():
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver',
                                             headers={'Authorization': 'Bearer ' + settings.worker_token}) as worker:
                    await process_claim(worker, {'task': task, 'lease_token': claimed['lease_token']}, model)
            async def snapshot(_client, repo, sha):
                return await git.snapshot(repo, sha)
            if scenario.endswith('_cancel'):
                assert client.post('/api/tasks/' + queued['id'] + '/cancel', headers={'X-Mango-Request': '1'}).status_code == 200
            elif scenario == 'ci_expired':
                with db.connection() as connection:
                    connection.execute("UPDATE tasks SET lease_until=now()-interval '1 second',attempts=2 WHERE id=%s", (claimed['id'],))
                assert db.claim('isolated-ai-fixture') is None
            else:
                with patch('mango.main.Gitea', return_value=git), \
                        patch('mango.snapshot.snapshot', side_effect=snapshot), \
                        patch('mango.worker.ProviderConfig.from_env', side_effect=ValueError('Invalid model settings')), \
                        patch('mango.execution.Sandbox', return_value=FixtureSandbox()):
                    asyncio.run(run_worker())
            fetched = client.get('/api/tasks/' + queued['id']).json()
            expected = {'setup_error': 'failed', 'ci_cancel': 'cancelled', 'paid_cancel': 'cancelled', 'ci_expired': 'timed_out'}.get(scenario, 'succeeded')
            assert fetched['state'] == expected, fetched.get('error')
            if scenario == 'plan':
                assert model.context['project_rules_context'] == {'AGENTS.md': "print('old')\n"}
                assert fetched['result']['plan_status'] == 'proposed' and fetched['result']['checked_sha'] is None
                assert fetched['result']['project_rules'][0]['source_sha'] == SHA
                assert client.post('/api/tasks', json={**data, 'kind':'fix'}, headers={'X-Mango-Request':'1'}).status_code == 422
            elif scenario in ('ci', 'setup_error'):
                assert fetched['result']['estimated_cost_usd'] == 0
                if scenario == 'ci':
                    assert fetched['result']['ci']['passed'] and fetched['result']['checked_sha'] == SHA
            if scenario.startswith('ci'):
                assert float(fetched['estimated_cost']) == 0
            with db.connection() as connection:
                row = connection.execute("SELECT * FROM budgets WHERE subject='user:1'").fetchone()
                assert float(row['reserved']) == 0
                assert float(row['spent']) == {'plan': .01, 'paid_cancel': .1}.get(scenario, 0)
    finally:
        app.dependency_overrides.clear(); app.dependency_overrides.update(overrides)
        settings.__dict__.update(old)
        with psycopg.connect(URL) as connection:
            connection.execute('DROP SCHEMA ' + schema + ' CASCADE')
