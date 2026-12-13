import asyncio
import json
import unittest

import httpx

from mango.execution import execute_task, StaleSourceError
from mango.provider import Provider, ProviderConfig, ProviderError, redact
from mango.sandbox import validate_path
from mango.worker import process_claim

SHA = "a" * 40
RESULT = "b" * 40


class FakeGitea:
    token = "private-token-value"
    def __init__(self):
        self.head = SHA
        self.allowed = True
        self.calls = []

    async def repo(self, repo):
        if not self.allowed:
            raise PermissionError("revoked")
        return {"permissions": {"push": True}, "html_url": "https://git.example/" + repo}

    async def file(self, repo, path, sha):
        return "print('old')\n" if sha == SHA else "print('new')\n"

    async def snapshot(self, repo, sha):
        return {'app.py':await self.file(repo,'app.py',sha)}

    async def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if method == "GET" and "/branches/" in path:
            return {"commit": {"id": self.head}}
        if method == "GET" and "/contents/" in path:
            return {"sha": "c" * 40}
        if method == "POST" and path.endswith("/contents"):
            return {"commit": {"sha": RESULT}}
        return {"html_url": "https://git.example/owner/repo/pulls/1"}

    async def pull(self, repo, number):
        return {"head": {"sha": self.head}}

    async def diff(self, repo, number):
        return "-old\n+new"


class FakeProvider:
    def __init__(self, text="answer", callback=None):
        self.text = text
        self.callback = callback
        self.context = None

    async def complete(self, instruction, context):
        self.context = context
        if self.callback:
            self.callback()
        return {"text": self.text, "usage": None, "estimated_cost_usd": None}


def task(kind="question"):
    return {"id": "1234", "repo": "owner/repo", "branch": "main", "source_sha": SHA,
            "kind": kind, "prompt": "Explain", "files": ["app.py"]}


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_repository_context_preserves_edit_scope(self):
        class Repository(FakeGitea):
            async def snapshot(self, repo, sha):
                return {'app.py': 'old', 'other.py': 'reference only'}
        provider = FakeProvider()
        t = {**task(), 'context_scope': 'repository'}
        result = await execute_task(t, Repository(), provider)
        self.assertIn('other.py', provider.context['files'])
        self.assertEqual(len(result['sources']), 2)
        t['kind'] = 'fix'
        provider.text = json.dumps({'files': [{'path': 'other.py', 'content': 'unauthorized'}]})
        with self.assertRaisesRegex(ValueError, 'Model patch rejected'):
            await execute_task(t, Repository(), provider)

    async def test_bounded_repair_and_new_test_file(self):
        class Model:
            calls = 0
            budgets = []
            def check_budget(self, instruction, context, budget):
                self.budgets.append(budget)
            async def complete(self, instruction, context):
                self.calls += 1
                if self.calls == 2:
                    assert context['failed_ci']['exit_code'] == 1
                return {'text': json.dumps({'summary': 'repair', 'files': [
                    {'path': 'app.py', 'content': str(self.calls)},
                    {'path': 'test_app.py', 'content': 'assert True'}]}),
                    'estimated_cost_usd': 0.1, 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
        class Runner:
            calls = 0
            async def run(self, files, command, sha, cancelled):
                self.calls += 1
                return {'passed': self.calls > 1, 'exit_code': int(self.calls == 1), 'log': 'assertion failed'}
        t = {**task('fix'), 'new_files': ['test_app.py'], 'max_attempts': 2,
             'budget': 1, 'ci_command': ['python', 'test_app.py']}
        model, runner, git = Model(), Runner(), FakeGitea()
        result = await execute_task(t, git, model, sandbox=runner)
        self.assertEqual(model.calls, 2)
        self.assertEqual(model.budgets, [0.5, 0.5])
        self.assertEqual(runner.calls, 3)
        self.assertEqual(result['checked_sha'], RESULT)
        self.assertEqual(result['usage']['total_tokens'], 30)
        self.assertAlmostEqual(result['estimated_cost_usd'], 0.2)
        publication = next(c[2]['json'] for c in git.calls if c[0] == 'POST' and c[1].endswith('/contents'))
        self.assertTrue(any(e['operation'] == 'create' and e['path'] == 'test_app.py' for e in publication['files']))

    async def test_pinned_context_and_citations(self):
        provider = FakeProvider()
        result = await execute_task(task(), FakeGitea(), provider)
        self.assertIn(SHA, result["sources"][0]["url"])
        self.assertEqual(provider.context["files"]["app.py"], "1: print('old')")
        self.assertIsNone(result["checked_sha"])

    async def test_revocation_during_model_prevents_publish(self):
        git = FakeGitea()
        provider = FakeProvider(callback=lambda: setattr(git, "allowed", False))
        with self.assertRaises(PermissionError):
            await execute_task(task(), git, provider)
        self.assertFalse(any(c[0] == "POST" for c in git.calls))

    async def test_stale_during_model_prevents_publish(self):
        git = FakeGitea()
        provider = FakeProvider(callback=lambda: setattr(git, "head", RESULT))
        with self.assertRaises(StaleSourceError):
            await execute_task(task(), git, provider)

    async def test_cancelled_before_context(self):
        async def cancelled():
            return True
        with self.assertRaises(asyncio.CancelledError):
            await execute_task(task(), FakeGitea(), FakeProvider(), cancelled)

    async def test_patch_cannot_add_workflow_or_escape(self):
        for path in ["../outside", ".gitea/workflows/ci.yml", "other.py"]:
            provider = FakeProvider(json.dumps({"files": [{"path": path, "content": "bad"}]}))
            git = FakeGitea()
            with self.assertRaises(ValueError):
                await execute_task(task("fix"), git, provider)
            self.assertFalse(any(c[0] == "POST" for c in git.calls))

    async def test_fix_tests_published_sha_not_source(self):
        class Runner:
            async def run(self, files, command, sha, cancelled):
                self.files, self.sha = files, sha
                return {"passed": False, "sha": sha, "exit_code": 1}
        runner = Runner()
        t = task("fix")
        t["ci_command"] = ["python", "app.py"]
        git = FakeGitea()
        result = await execute_task(t, git, FakeProvider(json.dumps({"summary": "repair", "files": [{"path": "app.py", "content": "print('new')\n"}]})), sandbox=runner)
        self.assertEqual(runner.sha, RESULT)
        self.assertEqual(result["checked_sha"], RESULT)
        self.assertFalse(result["ci"]["passed"])
        self.assertTrue(all("/repos/owner/repo/" in c[1] for c in git.calls))
        self.assertIn("failed", git.calls[-1][2]["json"]["body"])

    async def test_provider_error_never_echoes_secret_body(self):
        provider = Provider(ProviderConfig(model="test", api_key="secret"), httpx.MockTransport(lambda r: httpx.Response(429, text="secret")))
        with self.assertRaisesRegex(ProviderError, "HTTP 429") as caught:
            await provider.complete("analyze", {})
        self.assertNotIn("secret", str(caught.exception))

    async def test_unknown_provider_usage_is_not_zero(self):
        provider = Provider(ProviderConfig(model="test", api_key="secret"), httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})))
        result = await provider.complete("analyze", {})
        self.assertIsNone(result["usage"])
        self.assertIsNone(result["estimated_cost_usd"])

    async def test_budget_fails_closed_without_prices(self):
        provider = Provider(ProviderConfig(model="test", api_key="secret"))
        with self.assertRaisesRegex(ProviderError, "price ceilings"):
            provider.check_budget("analyze", {}, 1)
        provider = Provider(ProviderConfig(model="test", api_key="secret", input_usd_per_million=100, output_usd_per_million=100))
        with self.assertRaisesRegex(ProviderError, "exceeds"):
            provider.check_budget("analyze", {}, 0.01)

    async def test_provider_rejects_negative_usage(self):
        provider = Provider(ProviderConfig(model="test", api_key="secret"), httpx.MockTransport(lambda r: httpx.Response(200, json={
            "choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": -1, "completion_tokens": 1, "total_tokens": 0}})))
        with self.assertRaisesRegex(ProviderError, "invalid usage"):
            await provider.complete("analyze", {})

    async def test_worker_lost_lease_cancels_and_does_not_publish(self):
        calls = []
        async def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("/heartbeat"):
                return httpx.Response(409)
            if request.url.path.endswith("/finish"):
                self.assertEqual(json.loads(request.content)["state"], "cancelled")
                return httpx.Response(409)
            await asyncio.sleep(1)
            return httpx.Response(200, json={"value": {"permissions": {"push": True}}})
        async with httpx.AsyncClient(base_url="https://broker.test", transport=httpx.MockTransport(handler)) as client:
            await process_claim(client, {"task": task(), "lease_token": "lease"}, FakeProvider())
        self.assertTrue(calls[-1].endswith("/finish"))

    async def test_ci_does_not_call_provider(self):
        class Runner:
            async def run(self, files, command, sha, cancelled):
                return {"passed": True, "sha": sha, "exit_code": 0}
        provider = FakeProvider()
        t = task("ci")
        t["ci_command"] = ["python", "app.py"]
        result = await execute_task(t, FakeGitea(), provider, sandbox=Runner())
        self.assertIsNone(provider.context)
        self.assertEqual(result['estimated_cost_usd'], 0)
        self.assertEqual(result['cost_basis'], 'no_model_call')
        self.assertEqual(result["checked_sha"], SHA)

    async def test_redacts_logs_and_rejects_unsafe_paths(self):
        self.assertNotIn("abc", redact("password=abc"))
        for path in ["../a", "/a", ".git/config", "a\\b", ".env", "private.key"]:
            with self.assertRaises(ValueError):
                validate_path(path)


if __name__ == "__main__":
    unittest.main()
