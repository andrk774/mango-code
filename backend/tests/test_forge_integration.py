import uuid
import os
import pytest
pytestmark = pytest.mark.skipif(os.getenv("RUN_INTEGRATION")!="1",reason="Requires real Gitea/PostgreSQL")
from fastapi import HTTPException
from mango.forge import github_source
from test_api_integration import environment, client

@pytest.mark.parametrize('url',['http://github.com/a/b','https://github.com.evil/a/b','https://github.com:443/a/b','https://token@github.com/a/b','https://github.com/a/b?token=x','https://github.com/a/../b','https://127.0.0.1/a/b'])
def test_import_url_rejects_noncanonical(url):
    with pytest.raises(HTTPException): github_source(url)

def test_public_github_url():
    assert github_source('https://github.com/octocat/Hello-World')=='https://github.com/octocat/Hello-World'

def test_forge_pinned_read_and_permissions(client,environment):
    prefix='/api/forge/repos/'+environment['repo']
    response=client.get(prefix+'/tree',params={'ref':'main'})
    assert response.status_code==200,response.text
    data=response.json();sha=data['sha']
    assert any(x['path']=='app.py' for x in data['tree'])
    file=client.get(prefix+'/file',params={'sha':sha,'path':'app.py'})
    assert file.status_code==200,file.text
    assert file.json()['sha']==sha and file.json()['content']
    search=client.get(prefix+'/search',params={'sha':sha,'q':'app'})
    assert search.status_code==200 and search.json()['matches']
    assert client.get(prefix+'/file',params={'sha':'main','path':'app.py'}).status_code==422
    pulls=client.get(prefix+'/pulls')
    assert pulls.status_code==200
    if pulls.json():
        detail=client.get(prefix+'/pulls/'+str(pulls.json()[0]['number']))
        assert detail.status_code==200,detail.text
        assert detail.json()['sha']==detail.json()['pull']['head']['sha']
        assert isinstance(detail.json()['diff'],str)
    client.post('/api/session',json={'token':environment['outsider']['token']},headers={'X-Mango-Request':'1'})
    assert client.get(prefix+'/tree',params={'ref':'main'}).status_code in (403,404)
    assert client.get(prefix+'/file',params={'sha':sha,'path':'app.py'}).status_code in (403,404)

def test_create_private_repo(client,environment):
    import httpx
    name='forge-test-'+uuid.uuid4().hex[:10]
    response=client.post('/api/forge/repos',json={'name':name},headers={'X-Mango-Request':'1'})
    assert response.status_code==201,response.text
    try:
        protection=httpx.get('http://localhost:3300/api/v1/repos/'+response.json()['full_name']+'/branch_protections/main',headers={'Authorization':'token '+environment['owner']['token']})
        assert protection.status_code==200 and protection.json()['status_check_contexts']==['mango/ci']
        assert response.json()['private'] is True
        assert client.get('/api/forge/repos/'+response.json()['full_name']+'/tree',params={'ref':'main'}).status_code==200
    finally:
        result=httpx.delete('http://localhost:3300/api/v1/repos/'+environment['owner']['login']+'/'+name,headers={'Authorization':'token '+environment['owner']['token']})
        assert result.status_code==204

@pytest.mark.skipif(os.getenv('RUN_GITHUB_IMPORT')!='1',reason='Explicit public GitHub network integration')
@pytest.mark.parametrize('mirror',[False,True])
def test_real_public_github_import(client,environment,mirror):
    import httpx
    import time
    name='forge-github-'+uuid.uuid4().hex[:10]
    full_name=environment['owner']['login']+'/'+name
    headers={'Authorization':'token '+environment['owner']['token']}
    try:
        response=client.post('/api/forge/imports',json={'name':name,'source':'https://github.com/octocat/Hello-World','mirror':mirror},headers={'X-Mango-Request':'1'})
        assert response.status_code==202,response.text
        job=response.json()
        for _ in range(330):
            job=client.get('/api/forge/imports/'+job['id']).json()
            if job['state'] not in ('queued','running'): break
            time.sleep(1)
        assert job['state']=='succeeded',job
        assert job['result']['private'] is True
        assert job['result']['mirror'] is mirror
        for _ in range(30):
            tree=client.get('/api/forge/repos/'+full_name+'/tree',params={'ref':'master'})
            if tree.status_code==200: break
            time.sleep(1)
        assert tree.status_code==200,tree.text
        assert any(x['path']=='README' for x in tree.json()['tree'])
        file=client.get('/api/forge/repos/'+full_name+'/file',params={'sha':tree.json()['sha'],'path':'README'})
        assert file.status_code==200 and 'Hello World' in file.json()['content']
    finally:
        deleted=httpx.delete('http://localhost:3300/api/v1/repos/'+full_name,headers=headers)
        assert deleted.status_code in (204,404)
