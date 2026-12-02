import asyncio
import uuid
from types import SimpleNamespace
from datetime import datetime, timezone
from unittest.mock import AsyncMock
import httpx
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from mango import db, imports, oauth
from mango.forge import ImportRepo
from mango.rate_limit import client_address
from test_api_integration import environment, client, pytestmark


def test_login_throttle_cannot_be_bypassed_by_forwarded_headers(client, monkeypatch):
    monkeypatch.setenv('AUTH_RATE_LIMIT','3')
    for n in range(2):
        response=client.post('/api/session',json={'token':'invalid-fixture-token-123456'},headers={'X-Mango-Request':'1','X-Forwarded-For':f'10.0.0.{n}'})
        assert response.status_code != 429
    response=client.post('/api/session',json={'token':'invalid-fixture-token-123456'},headers={'X-Mango-Request':'1','X-Mango-Client-IP':'8.8.8.8'})
    assert response.status_code == 429
    assert 1 <= int(response.headers['retry-after']) <= 60
    assert client.get('/auth/gitea/start').status_code == 429
    assert client.get('/healthz').status_code == 200
    with db.connection() as conn:
        conn.execute("UPDATE auth_limits SET expires_at=now()-interval '1 second'")
    assert client.get('/auth/gitea/start').status_code != 429


@pytest.mark.asyncio
async def test_import_duplicate_timeout_restart_and_safe_reconciliation(environment,monkeypatch):
    db.migrate(); oauth.migrate()
    name='durable-'+uuid.uuid4().hex[:8]
    data=ImportRepo(name=name,source='https://github.com/octocat/Hello-World',mirror=True)
    fake=SimpleNamespace(request=AsyncMock(return_value=None))
    user={**environment['owner'],'id':987654}
    auth=({'id':user['id'],'login':user['login']},fake,{'token':'encrypted-test-only'})
    job=await imports.submit(data,auth)
    assert (await imports.submit(data,auth))['id']==job['id']
    with pytest.raises(HTTPException) as conflict:
        await imports.submit(data.model_copy(update={'mirror':False}),auth)
    assert conflict.value.status_code==409
    with pytest.raises(HTTPException): imports.owned(job['id'],-1)
    monkeypatch.setattr(oauth,'task_token',AsyncMock(return_value='fixture-token'))
    monkeypatch.setattr(imports,'Gitea',lambda _:fake)
    fake.request.side_effect=[None,httpx.ReadTimeout('test timeout')]
    await imports.run_once()
    row=imports.owned(job['id'],user['id'])
    assert row['state']=='uncertain' and row['token']==''
    fake.request.reset_mock();fake.request.side_effect=None
    assert not await imports.run_once()  # never silently replay uncertain POST
    fake.request.assert_not_called()
    repo={'id':123,'full_name':user['login']+'/'+name,'private':True,'mirror':True,'empty':False,
          'default_branch':'master','created_at':datetime.now(timezone.utc).isoformat(),'original_url':data.source}
    fake.request.return_value={**repo,'original_url':'https://github.com/other/repo'}
    assert (await imports.reconcile(row,fake))['state']=='uncertain'
    fake.request.return_value=repo
    assert (await imports.reconcile(row,fake))['state']=='succeeded'
    # A dead scheduler's job is fenced and becomes uncertain, never queued again.
    with db.connection() as conn:
        conn.execute("UPDATE repository_imports SET state='running',lease_until=now()-interval '1 second' WHERE id=%s",(job['id'],))
    assert imports.claim() is None
    assert imports.owned(job['id'],user['id'])['state']=='uncertain'
    with db.connection() as conn: conn.execute('DELETE FROM repository_imports WHERE id=%s',(job['id'],))
