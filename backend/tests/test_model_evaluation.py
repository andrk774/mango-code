import copy
import json
import pytest
from mango.model_evaluation import evaluate
from mango.provider import ProviderConfig


class Model:
    def __init__(self, cfg): self.cfg = cfg
    def check_budget(self, *args, **kwargs): pass
    async def complete_structured(self, instruction, context, schema):
        return {'text': json.dumps({'summary':'Candidate','files':[{'path':'calc.py','content':'candidate'}]}), 'estimated_cost_usd':0.01, 'usage':None}


@pytest.mark.asyncio
async def test_each_model_receives_identical_fixtures_and_candidate_is_not_verified():
    seen, checkpoints = [], []
    class Recording(Model):
        async def complete_structured(self, instruction, context, schema):
            seen.append((self.cfg.model, copy.deepcopy(context)))
            return await super().complete_structured(instruction, context, schema)
    report = await evaluate([ProviderConfig(model='a'), ProviderConfig(model='b')], 1, provider_factory=Recording,
                            checkpoint=lambda r: checkpoints.append(copy.deepcopy(r)))
    assert report['status'] == 'completed' and len(report['results']) == 4
    assert seen[0][1] == seen[2][1] and seen[1][1] == seen[3][1]
    assert all(x['valid_patch'] and x['tests_passed'] is None for x in report['results'])
    assert checkpoints[0]['results'][0]['status'] == 'request_pending'


@pytest.mark.asyncio
async def test_unknown_paid_usage_stops_the_comparison():
    class Unknown(Model):
        async def complete_structured(self, *args):
            return {'text':'{}','estimated_cost_usd':None}
    report = await evaluate([ProviderConfig(model='a'), ProviderConfig(model='b')], 1, provider_factory=Unknown)
    assert report['status'] == 'stopped_unknown_usage' and len(report['results']) == 1


@pytest.mark.asyncio
async def test_only_independent_sandbox_result_can_mark_tests_passed():
    class Checks:
        async def run(self, files, command, sha):
            assert command == ['python','test_calc.py'] and 'assert ' in files['test_calc.py']
            return {'passed':False}
    report = await evaluate([ProviderConfig(model='a')], 1, provider_factory=Model, sandbox=Checks())
    assert all(x['tests_passed'] is False for x in report['results'])


@pytest.mark.asyncio
async def test_duplicate_model_entries_are_rejected_before_any_provider_is_created():
    calls=[]
    def provider(cfg):
        calls.append(cfg.model)
        return Model(cfg)
    with pytest.raises(ValueError,match='distinct'):
        await evaluate([ProviderConfig(model='same'),ProviderConfig(model='same')],1,provider_factory=provider)
    assert calls==[]


def test_suite_checksum_is_not_silently_ignored_for_multiple_cases():
    from mango.model_evaluation import CASES,load_suite
    with pytest.raises(ValueError,match='checksum'):
        load_suite({'version':1,'snapshot_sha256':'0'*64,'cases':CASES})


@pytest.mark.parametrize('arguments,message', [(['--models','same','same'],'distinct'),(['--models','one','--budget','nan'],'finite')])
def test_evaluation_cli_validates_plan_before_creating_an_output(arguments,message,tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    output=tmp_path/'report.json'
    command=Path(__file__).resolve().parents[2]/'scripts'/'evaluate_models.py'
    result=subprocess.run([sys.executable,str(command),*arguments,'--output',str(output)],capture_output=True,text=True,timeout=10)
    assert result.returncode==2 and message in result.stderr
    assert not output.exists()
