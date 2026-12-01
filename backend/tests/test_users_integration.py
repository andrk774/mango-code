"""Real Gitea authorization checks; disposable DB schema, dedicated accounts only."""
import json
import os
from pathlib import Path
import secrets

import httpx
import pytest
from fastapi.testclient import TestClient
from test_api_integration import environment, client
from mango.main import app
from mango import db

pytestmark=pytest.mark.skipif(os.getenv('RUN_INTEGRATION')!='1',reason='Requires real Gitea/PostgreSQL and test admin fixture')
ROOT=Path(__file__).resolve().parents[2]
HEADERS={'X-Mango-Request':'1'}

def signin(c,token):
    response=c.post('/api/session',headers=HEADERS,json={'token':token})
    assert response.status_code==200
    return response.json()

@pytest.fixture
def admin(environment):
    credentials=json.loads((ROOT/'.runtime/admin-integration.json').read_text())
    with TestClient(app) as c:
        profile=signin(c,credentials['token'])
        assert profile['is_admin'] is True
        yield c,credentials
    with db.connection() as conn:
        conn.execute('TRUNCATE tasks,budgets,audit,deliveries,workers,sessions RESTART IDENTITY')

def test_non_admin_cannot_manage_accounts(client,environment):
    assert client.get('/api/admin/users').status_code==403
    assert client.get('/api/admin/user-audit').status_code==403
    assert client.post('/api/admin/users',headers=HEADERS,json={'username':'attack','email':'a@b.test','password':'Strong-Test-Password12'}).status_code==403
    assert client.patch('/api/admin/users/'+environment['owner']['login'],headers=HEADERS,json={'role':'admin','enabled':True,'full_name':''}).status_code==403

def test_admin_cannot_disable_or_demote_self(admin):
    c,credentials=admin
    for role,enabled in [('member',True),('admin',False)]:
        response=c.patch('/api/admin/users/'+credentials['login'],headers=HEADERS,json={'role':role,'enabled':enabled,'full_name':'Admin'})
        assert response.status_code==409

def test_admin_create_role_block_and_no_secrets(admin):
    c,credentials=admin
    login='test-managed-'+secrets.token_hex(4)
    password=secrets.token_urlsafe(24)
    response=c.post('/api/admin/users',headers=HEADERS,json={'username':login,'email':login+'@example.invalid','full_name':'Managed member','password':password})
    assert response.status_code==201,response.text
    assert response.json()['role']=='member'
    assert password not in response.text
    assert any(u['login']==login for u in c.get('/api/admin/users').json()['items'])
    with httpx.Client(base_url='http://localhost:3300/api/v1',headers={'Authorization':'token '+credentials['token']}) as gitea:
        # New accounts require a password change. Clear it ONLY for this test so a PAT can be exercised.
        gitea.patch('/admin/users/'+login,json={'source_id':0,'must_change_password':False}).raise_for_status()
        token_response=httpx.post('http://localhost:3300/api/v1/users/'+login+'/tokens',auth=(login,password),json={'name':'access-test','scopes':['read:user','read:repository']})
        assert token_response.status_code==201
        token=token_response.json()['sha1']
        try:
            with TestClient(app) as other:
                signin(other,token)
                updated=c.patch('/api/admin/users/'+login,headers=HEADERS,json={'role':'admin','enabled':True,'full_name':'Promoted'})
                assert updated.status_code==200,updated.text
                assert updated.json()['role']=='admin'
                assert other.get('/api/session').status_code==401
                signin(other,token)
                blocked=c.patch('/api/admin/users/'+login,headers=HEADERS,json={'role':'member','enabled':False,'full_name':'Blocked'})
                assert blocked.status_code==200,blocked.text
                assert blocked.json()['enabled'] is False
                assert other.get('/api/session').status_code==401
                assert other.post('/api/session',headers=HEADERS,json={'token':token}).status_code in (401,403)
            restored=c.patch('/api/admin/users/'+login,headers=HEADERS,json={'role':'member','enabled':True,'full_name':'Restored'})
            assert restored.status_code==200,restored.text
            with TestClient(app) as other:
                signin(other,token)
            audit=c.get('/api/admin/user-audit').text
            assert login in audit and password not in audit and token not in audit
        finally:
            # Disable only the dedicated managed fixture; never remove existing accounts.
            gitea.patch('/admin/users/'+login,json={'source_id':0,'admin':False,'prohibit_login':True}).raise_for_status()

def test_validation_does_not_echo_password(admin):
    c,_=admin
    response=c.post('/api/admin/users',headers=HEADERS,json={'username':'bad name','email':'invalid','password':'x-secret'})
    assert response.status_code==422 and 'x-secret' not in response.text

def test_project_roles_grant_and_revoke(client,environment):
    repo=environment['repo']; target=environment['outsider'];base='/api/repos/'+repo+'/members'
    listing=client.get(base)
    assert listing.status_code==200,listing.text
    try:
        with TestClient(app) as outsider:
            signin(outsider,target['token'])
            assert outsider.get(base).status_code==403
            for role in ['read','write','admin']:
                response=client.put(base+'/'+target['login'],headers=HEADERS,json={'role':role})
                assert response.status_code==200,response.text
                assert response.json()['effective_permission']==role
                listed=outsider.get('/api/repos').json()
                project=next(r for r in listed if r['full_name']==repo)
                assert project['permissions']['push']==(role!='read')
                assert outsider.get(base).status_code==(200 if role=='admin' else 403)
            assert client.delete(base+'/'+target['login'],headers=HEADERS).status_code==200
            assert repo not in [r['full_name'] for r in outsider.get('/api/repos').json()]
            assert outsider.get(base).status_code==403
    finally:
        client.delete(base+'/'+target['login'],headers=HEADERS)

def test_reader_cannot_grant_self_admin(client,environment):
    signin(client,environment['reader']['token'])
    path='/api/repos/'+environment['repo']+'/members/'+environment['reader']['login']
    assert client.put(path,headers=HEADERS,json={'role':'admin'}).status_code==403
    assert client.delete(path,headers=HEADERS).status_code==403

def test_owner_and_own_access_protected(client,environment):
    path='/api/repos/'+environment['repo']+'/members/'+environment['owner']['login']
    assert client.put(path,headers=HEADERS,json={'role':'read'}).status_code==409
    assert client.delete(path,headers=HEADERS).status_code==409
