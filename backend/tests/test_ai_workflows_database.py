"""Real isolated PostgreSQL persistence; Gitea and the model are explicit substitutes."""
import asyncio
import json
import os
import uuid

from cryptography.fernet import Fernet
import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest
from fastapi.testclient import TestClient

from mango import db
from mango.config import settings
from mango.execution import execute_task
from mango.main import app, session
from mango.security import encrypt
from test_execution import FakeGitea, FakeProvider, SHA

URL = os.getenv('MANGO_CODE_TEST_DATABASE_URL', '')
pytestmark = pytest.mark.skipif(not URL, reason='Requires explicit disposable local PostgreSQL database')


def test_plan_queue_rules_result_and_budget_use_real_database():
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
    async def auth():
        return ({'id':1,'login':'fixture'}, git, {'token': encrypt('fixture-gitea-token')})
    app.dependency_overrides[session] = auth
    try:
        with TestClient(app) as client:
            data = dict(repo='owner/repo', branch='main', kind='question', workflow='plan',
                        prompt='Prepare a plan', files=['app.py'], project_rules=['AGENTS.md'], budget=.1)
            created = client.post('/api/tasks', json=data, headers={'X-Mango-Request':'1'})
            assert created.status_code == 201, created.text
            queued = created.json()
            assert queued['workflow'] == 'plan' and queued['project_rules'] == ['AGENTS.md'] and queued['source_sha'] == SHA
            claimed = db.claim('isolated-ai-fixture')
            model = FakeProvider(json.dumps({'title':'Plan','steps':['Inspect','Test'],'files':['app.py'],'checks':['pytest']}))
            result = asyncio.run(execute_task({**claimed, **claimed['params']}, git, model))
            result['estimated_cost'] = .01
            assert db.finish(claimed['id'], 'succeeded', lease=claimed['lease_token'], result=result)
            fetched = client.get('/api/tasks/' + queued['id']).json()
            assert fetched['result']['plan_status'] == 'proposed' and fetched['result']['checked_sha'] is None
            assert fetched['result']['project_rules'][0]['source_sha'] == SHA
            assert client.post('/api/tasks', json={**data, 'kind':'fix'}, headers={'X-Mango-Request':'1'}).status_code == 422
            with db.connection() as connection:
                row = connection.execute("SELECT * FROM budgets WHERE subject='user:1'").fetchone()
                assert float(row['reserved']) == 0 and float(row['spent']) == .01
    finally:
        app.dependency_overrides.clear(); app.dependency_overrides.update(overrides)
        settings.__dict__.update(old)
        with psycopg.connect(URL) as connection:
            connection.execute('DROP SCHEMA ' + schema + ' CASCADE')
