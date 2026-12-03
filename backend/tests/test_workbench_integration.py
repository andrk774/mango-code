import os
import uuid
import base64
import httpx
import pytest
from mango import db
from test_api_integration import environment, client

pytestmark=pytest.mark.skipif(os.getenv('RUN_INTEGRATION')!='1',reason='Requires isolated PostgreSQL/Gitea')
HEADERS={'X-Mango-Request':'1'}


@pytest.fixture(scope='module')
def workbench_pull(environment):
    branch='workbench-'+uuid.uuid4().hex[:12]
    prefix='/repos/'+environment['repo']
    with httpx.Client(base_url='http://127.0.0.1:3300/api/v1',headers={'Authorization':'token '+environment['owner']['token']},timeout=30) as git:
        git.post(prefix+'/branches',json={'new_branch_name':branch,'old_branch_name':'main'}).raise_for_status()
        git.post(prefix+'/contents/'+branch+'.txt',json={'branch':branch,'message':'Disposable workbench review fixture','content':base64.b64encode(b'Local review regression fixture\n').decode()}).raise_for_status()
        created=git.post(prefix+'/pulls',json={'head':branch,'base':'main','title':'Workbench regression fixture'})
        created.raise_for_status();pull=created.json()
        try:
            yield pull
        finally:
            git.patch(prefix+'/pulls/'+str(pull['number']),json={'state':'closed'}).raise_for_status()
            git.delete(prefix+'/branches/'+branch).raise_for_status()


def create_task(client,environment,**changes):
    body=dict(repo=environment['repo'],branch='main',kind='question',prompt='Explain app',files=['app.py'],budget=.01)
    body.update(changes)
    response=client.post('/api/tasks',json=body,headers=HEADERS)
    assert response.status_code==201,response.text
    return response.json()


def test_session_continuation_is_owner_scoped_and_persists(client,environment):
    first=create_task(client,environment)
    running=client.post('/api/tasks',json=dict(repo=environment['repo'],branch='main',kind='question',prompt='Again',files=['app.py'],budget=.01,parent_task_id=first['id']),headers=HEADERS)
    assert running.status_code==409
    db.finish(first['id'],'succeeded',result={'text':'Prior answer','estimated_cost':0})
    second=create_task(client,environment,prompt='Continue',parent_task_id=first['id'])
    assert second['session_id']==first['id']
    thread=client.get('/api/tasks/'+second['id']+'/thread').json()
    assert [x['id'] for x in thread['tasks']]==[first['id'],second['id']]
    with db.connection() as conn:
        params=conn.execute('SELECT params FROM tasks WHERE id=%s',(second['id'],)).fetchone()['params']
    assert params['conversation'][-1]['text']=='Prior answer'
    assert 'conversation' not in second and 'token' not in second
    client.post('/api/session',json={'token':environment['outsider']['token']},headers=HEADERS)
    assert client.get('/api/tasks/'+first['id']+'/thread').status_code==404


def test_security_scan_pinned_report_permissions_and_stale_guard(client,environment):
    prefix='/api/workbench/repos/'+environment['repo']+'/security'
    initial=client.get(prefix,params={'branch':'main'})
    assert initial.status_code==200,initial.text
    sha=initial.json()['current_sha']
    assert client.post(prefix,json={'branch':'main','expected_sha':'0'*40},headers=HEADERS).status_code==409
    result=client.post(prefix,json={'branch':'main','expected_sha':sha},headers=HEADERS)
    assert result.status_code==201,result.text
    assert result.json()['result']['scanned_files']>0
    latest=client.get(prefix,params={'branch':'main'}).json()
    assert latest['scan']['id']==result.json()['id'] and not latest['stale']
    client.post('/api/session',json={'token':environment['outsider']['token']},headers=HEADERS)
    assert client.get(prefix,params={'branch':'main'}).status_code in (403,404)
    assert client.post(prefix,json={'branch':'main','expected_sha':sha},headers=HEADERS).status_code in (403,404)


def test_pr_review_read_and_stale_write_do_not_publish(client,environment,workbench_pull):
    pulls=[workbench_pull]
    number=pulls[0]['number']
    prefix='/api/workbench/repos/'+environment['repo']+'/pulls/'+str(number)
    response=client.get(prefix)
    assert response.status_code==200,response.text
    assert response.json()['sha']==pulls[0]['head']['sha']
    before=len(response.json()['reviews'])
    stale=client.post(prefix+'/reviews',json={'expected_sha':'0'*40,'event':'COMMENT','body':'must not publish'},headers=HEADERS)
    assert stale.status_code==409
    assert len(client.get(prefix).json()['reviews'])==before
    client.post('/api/session',json={'token':environment['outsider']['token']},headers=HEADERS)
    assert client.get(prefix).status_code in (403,404)
    assert client.post(prefix+'/reviews',json={'expected_sha':pulls[0]['head']['sha'],'event':'COMMENT','body':'must not publish'},headers=HEADERS).status_code in (403,404)


def test_issue_create_close_reopen_and_reader_cannot_write(client,environment):
    prefix='/api/workbench/repos/'+environment['repo']+'/issues'
    created=client.post(prefix,json={'title':'Workbench regression '+uuid.uuid4().hex[:8],'body':'Disposable integration issue. No AI request.'},headers=HEADERS)
    assert created.status_code==201,created.text
    number=created.json()['number']
    try:
        assert any(x['number']==number for x in client.get(prefix).json())
        for state in ('closed','open'):
            result=client.patch(prefix+'/'+str(number),json={'state':state},headers=HEADERS)
            assert result.status_code==200,result.text
            assert result.json()['state']==state
        client.post('/api/session',json={'token':environment['reader']['token']},headers=HEADERS)
        assert client.get(prefix).status_code==200
        assert client.post(prefix,json={'title':'Must not publish'},headers=HEADERS).status_code==403
        assert client.patch(prefix+'/'+str(number),json={'state':'closed'},headers=HEADERS).status_code==403
    finally:
        client.post('/api/session',json={'token':environment['owner']['token']},headers=HEADERS)
        assert client.patch(prefix+'/'+str(number),json={'state':'closed'},headers=HEADERS).status_code==200


def test_review_comment_is_published_on_exact_commit(client,environment,workbench_pull):
    pulls=[workbench_pull]
    pull=pulls[0];prefix='/api/workbench/repos/'+environment['repo']+'/pulls/'+str(pull['number'])
    result=client.post(prefix+'/reviews',json={'expected_sha':pull['head']['sha'],'event':'COMMENT','body':'Automated local integration review: exact commit binding. No approval.'},headers=HEADERS)
    assert result.status_code==201,result.text
    review=result.json()
    assert review['commit_id']==pull['head']['sha'] and review['state']=='COMMENT'
    import asyncio
    from mango.gitea import Gitea
    try:
        assert any(r['id']==review['id'] for r in client.get(prefix).json()['reviews'])
    finally:
        asyncio.run(Gitea(environment['owner']['token']).request('DELETE',f"/repos/{environment['repo']}/pulls/{pull['number']}/reviews/{review['id']}"))
