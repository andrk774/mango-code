import base64
import json
import pytest
from mango.workbench import inspect_source, scan_source
from mango.execution import execute_task
from test_execution import FakeGitea, FakeProvider, task


def test_scanner_does_not_store_secret_values_or_source_lines():
    secret='gh'+'p_'+'a'*36
    content='credential = "'+secret+'"\n'+ 'eval(request.args["query"])\n'
    findings=inspect_source('src/app.py',content)
    assert [x['rule'] for x in findings]==['github-token','dynamic-execution']
    assert findings[0]['line']==1 and findings[1]['confidence']=='needs_review'
    assert secret not in json.dumps(findings)
    assert 'credential' not in json.dumps(findings)


@pytest.mark.asyncio
async def test_scanner_marks_unsupported_files_and_caps_incomplete():
    class Client:
        async def request(self,method,path,**kwargs):
            if '/trees/' in path:
                return {'tree':[{'type':'blob','mode':'100644','path':'app.py','sha':'a','size':10},
                                {'type':'blob','mode':'100644','path':'large.dat','sha':'b','size':200001},
                                {'type':'blob','mode':'120000','path':'link','sha':'c'}]}
            return {'content':base64.b64encode(b'print(1)').decode()}
    result=await scan_source(Client(),'owner/repo','a'*40)
    assert not result['complete'] and result['scanned_files']==1
    assert result['skipped_files']==['large.dat','link']
    assert result['findings']==[]


@pytest.mark.asyncio
async def test_history_is_bounded_redacted_and_current_sha_stays_authoritative():
    provider=FakeProvider()
    source=FakeGitea()
    t=task()
    t['conversation']=[{'role':'user','text':source.token+' old context','sha':'b'*40}]*20
    await execute_task(t,source,provider)
    assert provider.context['source_sha']=='a'*40
    assert len(provider.context['previous_turns'])<=8
    assert source.token not in json.dumps(provider.context)


def test_no_signature_is_not_a_blanket_security_verdict():
    assert inspect_source('safe.py','print("hello")')==[]


def test_missing_issue_scope_preserves_code_review_and_reports_incomplete_discussion():
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from mango.workbench import router
    class Client:
        async def repo(self,name): return {'permissions':{'pull':True}}
        async def pull(self,name,number): return {'head':{'sha':'a'*40}}
        async def request(self,method,path,**kwargs):
            if path.endswith('/comments'): raise HTTPException(403,'Denied')
            if path.endswith('/status'): return {'statuses':None}
            return None
    async def auth(): return ({'id':1},Client())
    app=FastAPI();app.include_router(router(auth))
    with TestClient(app) as client:
        result=client.get('/api/workbench/repos/team/repo/pulls/1')
    assert result.status_code==200
    data=result.json()
    assert data['reviews']==[] and data['checks']['statuses']==[]
    assert len(data['warnings'])==1 and 'read:issue' in data['warnings'][0]

