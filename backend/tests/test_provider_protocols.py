import asyncio
import json
from dataclasses import replace
from unittest.mock import patch

import httpx
import pytest

from mango.ai_workflows import Plan
from mango.provider import Provider, ProviderConfig, ProviderError
from mango.worker import process_claim


def config(kind="openai", **kwargs):
    return ProviderConfig(kind=kind, model="fixture-model", api_key="test-only-key",
                          input_usd_per_million=1, output_usd_per_million=2, **kwargs)


def response(kind, text="answer"):
    if kind == "anthropic":
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 5}}
    if kind == "responses":
        return {"status": "completed", "output": [{"type": "reasoning"}, {"type": "message", "status": "completed",
                "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": 10, "output_tokens": 5}}
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,route", [("openai", "/chat/completions"), ("responses", "/responses"), ("anthropic", "/messages")])
async def test_normalized_usage_and_native_schema_contracts(kind, route):
    requests = []
    def transport(request):
        requests.append(request)
        return httpx.Response(200, json=response(kind))
    model = Provider(config(kind, structured_outputs=True), httpx.MockTransport(transport))
    result = await model.complete_structured("Plan", {"files": {"app.py": "hello"}}, Plan.model_json_schema())
    assert len(requests) == 1 and requests[0].url.path == "/v1" + route
    assert result["usage"] == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    assert result["estimated_cost_usd"] == 0.00002 and result["actual_cost_usd"] is None
    payload = json.loads(requests[0].content)
    if kind == "anthropic":
        assert requests[0].headers["x-api-key"] == "test-only-key"
        assert "authorization" not in requests[0].headers
        assert payload["output_config"]["format"]["schema"]["additionalProperties"] is False
    else:
        assert requests[0].headers["authorization"] == "Bearer test-only-key"
    if kind == "responses":
        assert payload["store"] is False
        assert payload["text"]["format"]["strict"] is True
    if kind == "openai":
        assert payload["response_format"]["json_schema"]["strict"] is True


@pytest.mark.asyncio
async def test_local_never_forwards_cloud_key_and_missing_usage_is_zero_api_charge():
    seen = []
    def transport(request):
        seen.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    model = Provider(replace(config("local"), endpoint="http://127.0.0.1:11434/v1"), httpx.MockTransport(transport))
    result = await model.complete("Read", {})
    assert "authorization" not in seen[0].headers and "x-api-key" not in seen[0].headers
    assert result["estimated_cost_usd"] == 0 and result["usage"] is None
    assert result["cost_basis"] == "local_no_api_charge"
    with patch.dict("os.environ", {"MODEL_PROVIDER": "local", "MODEL_API_KEY": "cloud-key"}), patch("mango.provider.load_key", side_effect=AssertionError("must not read key")):
        assert ProviderConfig.from_env().api_key == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,endpoint", [("local", "https://example.com/v1"), ("anthropic", "http://localhost/v1"), ("responses", "https://user:pass@example.com/v1")])
async def test_invalid_endpoints_make_no_request(kind, endpoint):
    model = Provider(replace(config(kind), endpoint=endpoint), httpx.MockTransport(lambda r: pytest.fail("network call")))
    with pytest.raises(ProviderError):
        await model.complete("Read", {})


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["openai", "responses", "anthropic"])
async def test_missing_usage_is_unknown_and_no_paid_retry(kind):
    value = response(kind)
    del value["usage"]
    model = Provider(config(kind), httpx.MockTransport(lambda r: httpx.Response(200, json=value)))
    assert (await model.complete("Read", {}))["estimated_cost_usd"] is None
    count = 0
    def unavailable(request):
        nonlocal count
        count += 1
        return httpx.Response(429, text="test-only-key must never leak")
    model.transport = httpx.MockTransport(unavailable)
    with pytest.raises(ProviderError) as error:
        await model.complete("Read", {})
    assert count == 1 and "test-only-key" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["openai", "responses", "anthropic"])
async def test_truncation_and_invalid_usage_rejected(kind):
    value = response(kind)
    if kind == "anthropic": value["stop_reason"] = "max_tokens"
    elif kind == "responses": value["status"] = "incomplete"
    else: value["choices"][0]["finish_reason"] = "length"
    model = Provider(config(kind), httpx.MockTransport(lambda r: httpx.Response(200, json=value)))
    with pytest.raises(ProviderError): await model.complete("Read", {})
    value = response(kind)
    value["usage"]["prompt_tokens" if kind == "openai" else "input_tokens"] = True
    with pytest.raises(ProviderError, match="invalid usage"): await model.complete("Read", {})


@pytest.mark.asyncio
async def test_claude_cache_accounting_is_explicitly_unknown():
    value = response("anthropic")
    value["usage"]["cache_creation_input_tokens"] = 10
    result = await Provider(config("anthropic"), httpx.MockTransport(lambda r: httpx.Response(200, json=value))).complete("Read", {})
    assert result["estimated_cost_usd"] is None and result["cost_basis"] == "unknown"


@pytest.mark.asyncio
async def test_cancellation_interrupts_request_without_retry():
    called, release = asyncio.Event(), asyncio.Event()
    count = 0
    async def transport(request):
        nonlocal count
        count += 1
        called.set()
        await release.wait()
        return httpx.Response(200, json=response("responses"))
    pending = asyncio.create_task(Provider(config("responses"), httpx.MockTransport(transport)).complete("Read", {}))
    await asyncio.wait_for(called.wait(), timeout=2)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError): await pending
    assert count == 1


def test_roles_share_price_ceiling_and_schema_counts_toward_budget():
    cfg = config("responses", explain_model="small", fix_model="large", plan_model="planner")
    assert cfg.for_task({"kind": "fix"}).model == "large"
    assert cfg.for_task({"kind": "question", "workflow": "plan"}).model == "planner"
    assert cfg.for_task({"kind": "question"}).model == "fixture-model"
    model = Provider(cfg)
    with pytest.raises(ProviderError, match="exceeds"):
        model.check_budget("Read", {}, 0.011, schema={"description": "x" * 10000})


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['openai', 'local'])
async def test_worker_timeout_keeps_paid_cost_unknown_but_local_api_cost_zero(kind):
    finished = []
    def transport(request):
        if request.url.path.endswith('/finish'):
            finished.append(json.loads(request.content))
        return httpx.Response(200, json={'cancelled':False})
    with patch('mango.worker.execute_task', side_effect=TimeoutError('fixture timeout')):
        async with httpx.AsyncClient(base_url='https://broker.test', transport=httpx.MockTransport(transport)) as client:
            await process_claim(client, {'task':{'id':'fixture'},'lease_token':'fixture-lease'}, Provider(config(kind)))
    assert finished[0]['state'] == 'timed_out'
    if kind == 'local':
        assert finished[0]['result']['estimated_cost_usd'] == 0
    else:
        assert finished[0]['result'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('phase', ['provider', 'deadline'])
async def test_worker_setup_failure_finishes_without_starting_execution_or_charging(phase):
    finished = []
    def transport(request):
        assert request.url.path.endswith('/finish')
        finished.append(json.loads(request.content))
        return httpx.Response(200, json={'ok': True})
    environment = {'TASK_TIMEOUT': 'invalid' if phase == 'deadline' else '600'}
    with patch.dict('os.environ', environment), \
            patch('mango.worker.ProviderConfig.from_env', side_effect=ValueError('Invalid model settings')) as factory, \
            patch('mango.worker.execute_task') as execute:
        async with httpx.AsyncClient(base_url='https://broker.test', transport=httpx.MockTransport(transport)) as client:
            await process_claim(client, {'task': {'id': 'fixture'}, 'lease_token': 'fixture-lease'},
                                None if phase == 'provider' else Provider(config()))
        execute.assert_not_called()
        assert factory.call_count == (1 if phase == 'provider' else 0)
    assert len(finished) == 1 and finished[0]['state'] == 'failed'
    assert finished[0]['result']['estimated_cost_usd'] == 0
    assert finished[0]['result']['cost_basis'] == 'no_model_call'


@pytest.mark.asyncio
async def test_ci_failure_needs_no_model_configuration_and_has_no_api_charge():
    finished = []
    def transport(request):
        if request.url.path.endswith('/finish'):
            finished.append(json.loads(request.content))
        return httpx.Response(200, json={'cancelled': False})
    with patch('mango.worker.ProviderConfig.from_env', side_effect=AssertionError('CI must not load model configuration')), \
            patch('mango.worker.execute_task', side_effect=RuntimeError('CI runner unavailable')) as execute:
        async with httpx.AsyncClient(base_url='https://broker.test', transport=httpx.MockTransport(transport)) as client:
            await process_claim(client, {'task': {'id': 'fixture', 'kind': 'ci'}, 'lease_token': 'fixture-lease'})
        execute.assert_awaited_once()
    assert finished[0]['state'] == 'failed'
    assert finished[0]['error'] == 'CI runner unavailable'
    assert finished[0]['result']['estimated_cost_usd'] == 0
    assert finished[0]['result']['cost_basis'] == 'no_model_call'
