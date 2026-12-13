import hashlib
import json
import httpx
import pytest
from mango.workflow_contracts import acceptance
from mango.model_evaluation import evaluate, load_suite
from mango.provider import Provider, ProviderConfig
from mango.execution import execute_task
from test_execution import FakeGitea, FakeProvider, task, SHA


def test_acceptance_needs_exact_revision_evidence_and_successful_task():
    t = {**task(), 'state':'succeeded', 'params':{'acceptance':[{'id':'check','type':'check','text':'Tests'},{'id':'manual','type':'manual','text':'UI'}]},
         'result':{'text':'All tests passed!', 'result_sha':SHA}}
    assert [r['status'] for r in acceptance(t)['criteria']] == ['pending','pending']
    t['result'].update(checked_sha=SHA, ci={'sha':'b'*40, 'passed':True})
    assert acceptance(t)['criteria'][0]['status']=='pending'
    t['result']['ci']['sha']=SHA
    t['params']['acceptance_evidence']={'manual':{'revision':SHA}}
    assert acceptance(t)['ready']
    t['stale']=True
    assert not acceptance(t)['ready'] and all(r['status']=='stale' for r in acceptance(t)['criteria'])


@pytest.mark.asyncio
async def test_docs_patch_limits_model_editable_scope_and_blocks_application_changes():
    model=FakeProvider(json.dumps({'summary':'Docs','files':[{'path':'app.py','content':'print(2)'}]}))
    t={**task('fix'),'workflow':'docs','files':['app.py','README.md'],'new_files':['docs/API.md'], 'acceptance':[{'id':'docs','type':'manual','text':'API matches source'}]}
    git=FakeGitea()
    with pytest.raises(ValueError, match='Model patch rejected'):
        await execute_task(t,git,model)
    assert model.context['editable_files']==['README.md']
    assert model.context['allowed_new_files']==['docs/API.md']
    assert model.context['requested_acceptance']==t['acceptance']
    assert not any(method=='POST' for method,_,_ in git.calls)


@pytest.mark.asyncio
async def test_diagnosis_reads_models_without_generating_or_sending_local_key():
    def transport(request):
        assert request.method=='GET' and request.url.path=='/v1/models'
        assert 'Authorization' not in request.headers
        return httpx.Response(200,json={'data':[{'id':'fixture'}]})
    report=await Provider(ProviderConfig(kind='local',endpoint='http://127.0.0.1:11434/v1',model='fixture',api_key='must-not-send'),httpx.MockTransport(transport)).diagnose()
    assert report['model_available'] and not report['generation_tested'] and report['tool_calling']=='not_tested'


@pytest.mark.asyncio
async def test_real_project_suite_keeps_multifile_tests_and_compares_verified_candidates():
    files={'app.js':'module.exports = 1;','test.js':'require("node:assert").equal(require("./app"),2)','README.md':'Код'}
    checksum=hashlib.sha256(json.dumps(sorted(files.items()),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    suite={'version':1,'snapshot_sha256':checksum,'cases':[{'id':'project','prompt':'Return 2','files':files,'editable':['app.js'],'context_files':['app.js','test.js'],'runtime':'node','command':['node','test.js']}]}
    cases=load_suite(suite); seen=[]
    class Model:
        def __init__(self,cfg): self.cfg=cfg
        def check_budget(self,*args,**kwargs): pass
        async def complete_structured(self,instruction,context,schema):
            seen.append(context)
            return {'text':json.dumps({'summary':'Change','files':[{'path':'test.js' if self.cfg.model=='bad' else 'app.js','content':'module.exports = 2;'}]}),'estimated_cost_usd':.01}
    class Runner:
        runtime='node'
        async def run(self,candidate,command,sha):
            assert candidate['test.js']==files['test.js'] and candidate['README.md']==files['README.md']
            assert command==['node','test.js'] and candidate['app.js']=='module.exports = 2;'
            return {'passed':True}
    report=await evaluate([ProviderConfig(model='good'),ProviderConfig(model='bad')],1,cases=cases,provider_factory=Model,sandbox_factory=lambda runtime:Runner())
    assert seen[0]==seen[1]
    assert report['ranking'][0]['model']=='good' and report['ranking'][0]['ranked']
    assert report['results'][1]['status']=='patch_rejected'
    unverified=await evaluate([ProviderConfig(model='good')],1,cases=cases,provider_factory=Model)
    assert not unverified['ranking'][0]['ranked']
    suite['cases'][0]['files']['app.js']='changed'
    with pytest.raises(ValueError,match='checksum'): load_suite(suite)
