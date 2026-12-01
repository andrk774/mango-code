import os
from urllib.parse import urlparse,parse_qs
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api_integration import environment
from mango import oauth, db

pytestmark=pytest.mark.skipif(os.getenv('RUN_INTEGRATION')!='1',reason='Requires real isolated PostgreSQL/Gitea')

@pytest.fixture
def oauth_client(environment,monkeypatch):
    db.migrate();oauth.migrate()
    monkeypatch.setenv('GITEA_OAUTH_CLIENT_ID','test-client')
    monkeypatch.setenv('GITEA_OAUTH_CLIENT_SECRET','test-secret')
    app=FastAPI();app.include_router(oauth.router())
    with TestClient(app) as client:
        yield client

def test_pkce_browser_binding_and_replay(oauth_client,environment,monkeypatch):
    client=oauth_client
    start=client.get('/auth/gitea/start',follow_redirects=False)
    assert start.status_code==302
    params=parse_qs(urlparse(start.headers['location']).query)
    assert params['code_challenge_method']==['S256']
    assert params['scope']==['write:user write:repository write:issue']
    assert 'test-secret' not in start.headers['location']
    state=params['state'][0]
    assert 'httponly' in start.headers['set-cookie'].lower()
    called=[]
    async def exchange(fields):
        called.append(fields)
        assert fields['code_verifier']
        return {'access_token':environment['owner']['token'],'refresh_token':'refresh-fixture','expires_in':3600}
    monkeypatch.setattr(oauth,'exchange',exchange)
    binding=client.cookies.get('mango_oauth_state')
    client.cookies.clear()
    assert client.get('/auth/gitea/callback',params={'state':state,'code':'code'},follow_redirects=False).status_code==400
    assert not called
    client.cookies.set('mango_oauth_state',binding,path='/auth/gitea')
    callback=client.get('/auth/gitea/callback',params={'state':state,'code':'code'},follow_redirects=False)
    assert callback.status_code==303,callback.text
    assert environment['owner']['token'] not in callback.text
    assert client.get('/auth/gitea/callback',params={'state':state,'code':'code'},follow_redirects=False).status_code==400
    assert len(called)==1

def test_disabled_configuration(oauth_client,monkeypatch):
    monkeypatch.delenv('GITEA_OAUTH_CLIENT_SECRET')
    assert oauth_client.get('/auth/gitea/status').json()=={'enabled':False}
    assert oauth_client.get('/auth/gitea/start').status_code==503


def test_expired_state_is_rejected(oauth_client,monkeypatch):
    response=oauth_client.get('/auth/gitea/start',follow_redirects=False)
    state=parse_qs(urlparse(response.headers['location']).query)['state'][0]
    with db.connection() as conn:
        conn.execute("UPDATE oauth_states SET expires_at=now()-interval '1 minute' WHERE state=%s",(oauth.digest(state),))
    async def forbidden(fields):
        pytest.fail('Expired state must never reach token exchange')
    monkeypatch.setattr(oauth,'exchange',forbidden)
    response=oauth_client.get('/auth/gitea/callback',params={'state':state,'code':'expired'},follow_redirects=False)
    assert response.status_code==400
