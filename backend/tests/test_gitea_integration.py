"""Real Gitea + Docker integration; deterministic model fixture, never a live AI claim."""
import asyncio
import json
import os
from pathlib import Path
import unittest
import uuid

import httpx

from mango.execution import execute_task
from mango.gitea import Gitea
from mango.worker import process_claim

ROOT = Path(__file__).resolve().parents[2]


class FixtureModel:
    def __init__(self, text):
        self.text = text

    async def complete(self, instruction, context):
        return {"text": self.text, "usage": None, "estimated_cost_usd": None, "actual_cost_usd": None,
                "model": "TEST FIXTURE (no external model call)"}


@unittest.skipUnless(os.getenv("RUN_GITEA_TESTS") == "1", "Requires explicitly enabled real Gitea integration")
class GiteaIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 2

    async def test_fix_commit_ci_status_and_review_on_real_gitea(self):
        credentials = json.loads(Path(os.getenv("INTEGRATION_CREDENTIALS", str(ROOT / '.runtime/integration.json'))).read_text())
        repo = credentials["repo"]
        gitea = Gitea(credentials["owner"]["token"])
        sha = (await gitea.request("GET", f"/repos/{repo}/branches/main"))["commit"]["id"]
        task_id = str(uuid.uuid4())
        task = {"id": task_id, "repo": repo, "branch": "main", "source_sha": sha, "kind": "fix",
                "prompt": "TEST FIXTURE: correct addition", "files": ["app.py"],
                "ci_command": ["python", "-c", "import app; assert app.add(2,3)==5; print('test passed')"]}
        model = FixtureModel(json.dumps({"summary": "TEST FIXTURE: addition", "files": [
            {"path": "app.py", "content": "def add(a, b):\n    return a + b\n"}]}))
        result = await execute_task(task, gitea, model)
        self.assertNotEqual(sha, result["result_sha"])
        self.assertEqual(result["checked_sha"], result["result_sha"])
        self.assertTrue(result["ci"]["passed"], result["ci"]["log"])
        self.assertEqual(result["ci"]["sha"], result["result_sha"])
        pr_number = int(result["pr_url"].rstrip("/").split("/")[-1])
        pull = await gitea.pull(repo, pr_number)
        self.assertEqual(pull["head"]["sha"], result["result_sha"])
        self.assertEqual(pull["base"]["sha"], sha)
        self.assertEqual(pull["head"]["repo"]["full_name"], repo)
        statuses = await gitea.request("GET", f"/repos/{repo}/statuses/{result['result_sha']}")
        self.assertTrue(any(s["context"] == "mango/ci" and s["status"] == "success" for s in statuses))
        review_task = {**task, "id": str(uuid.uuid4()), "kind": "review", "source_sha": result["result_sha"], "pr_number": pr_number}
        review = await execute_task(review_task, gitea, FixtureModel("TEST FIXTURE: app.py:2 adds its arguments. No external AI was called."))
        self.assertTrue(review["comment_url"])
        comments = await gitea.request("GET", f"/repos/{repo}/issues/{pr_number}/comments")
        self.assertTrue(any(result["result_sha"] in c["body"] and "TEST FIXTURE" in c["body"] for c in comments))
        # Main is unchanged; the fixture PR remains reviewable and unmerged.
        current = (await gitea.request("GET", f"/repos/{repo}/branches/main"))["commit"]["id"]
        self.assertEqual(current, sha)


    async def test_documentation_creates_separate_pr_and_preserves_application(self):
        credentials=json.loads(Path(os.getenv("INTEGRATION_CREDENTIALS",str(ROOT/'.runtime/integration.json'))).read_text())
        repo=credentials['repo'];gitea=Gitea(credentials['owner']['token'])
        sha=(await gitea.request('GET',f'/repos/{repo}/branches/main'))['commit']['id']
        source=await gitea.file(repo,'app.py',sha)
        task={'id':str(uuid.uuid4()),'repo':repo,'branch':'main','source_sha':sha,'kind':'fix','workflow':'docs',
              'prompt':'Document the fixture API','files':['app.py'],'new_files':['docs/API.md'],
              'ci_command':['python','-c',"from pathlib import Path; assert 'add' in Path('docs/API.md').read_text()"]}
        model=FixtureModel(json.dumps({'summary':'TEST FIXTURE: docs only','files':[{'path':'docs/API.md','content':'# API\n\nadd(a, b) is defined in app.py.\n'}]}))
        result=await execute_task(task,gitea,model)
        self.assertTrue(result['ci']['passed'],result['ci'].get('log'))
        self.assertEqual(await gitea.file(repo,'app.py',result['result_sha']),source)
        self.assertEqual((await gitea.request('GET',f'/repos/{repo}/branches/main'))['commit']['id'],sha)
        pull=await gitea.pull(repo,int(result['pr_url'].rstrip('/').split('/')[-1]))
        self.assertEqual(pull['head']['sha'],result['checked_sha'])


@unittest.skipUnless(os.getenv("RUN_BROKER_TESTS") == "1", "Requires real API, PostgreSQL, Gitea and Docker with an idle queue")
class BrokerIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 2

    async def test_http_broker_ci_fix_review(self):
        credentials = json.loads(Path(os.getenv("INTEGRATION_CREDENTIALS", str(ROOT / '.runtime/integration.json'))).read_text())
        env = dict(line.split("=", 1) for line in (ROOT / '.env').read_text().splitlines() if line and not line.startswith("#") and "=" in line)
        base = os.getenv("INTEGRATION_API_URL", "http://localhost:8010")
        async with httpx.AsyncClient(base_url=base, headers={"X-Mango-Request": "1"}, timeout=30, trust_env=False) as user, \
                   httpx.AsyncClient(base_url=base, headers={"Authorization": "Bearer " + env["WORKER_TOKEN"]}, timeout=30, trust_env=False) as worker:
            response = await user.post("/api/session", json={"token": credentials["owner"]["token"]})
            self.assertEqual(response.status_code, 200)
            async def run(kind, model, **params):
                payload = {"repo": credentials["repo"], "branch": "main", "kind": kind, "prompt": "TEST FIXTURE: broker integration",
                           "files": ["app.py"], "budget": 0.01, **params}
                created = await user.post("/api/tasks", json=payload)
                self.assertEqual(created.status_code, 201, created.text)
                task_id = created.json()["id"]
                claim = await worker.post("/internal/claim", json={"worker": "integration-worker"})
                self.assertEqual(claim.status_code, 200, claim.text)
                self.assertEqual(claim.json()["task"]["id"], task_id, "Queue must be idle before integration test")
                self.assertNotIn("token", claim.json()["task"])
                await process_claim(worker, claim.json(), model)
                finished = await user.get("/api/tasks/" + task_id)
                self.assertEqual(finished.status_code, 200)
                result = finished.json()
                self.assertEqual(result["state"], "succeeded", result.get("error"))
                return result["result"]
            ci = await run("ci", FixtureModel("must never be called"), ci_command=["python", "-m", "compileall", "-q", "."])
            self.assertTrue(ci["ci"]["passed"])
            self.assertEqual(ci['estimated_cost_usd'], 0)
            self.assertEqual(ci['cost_basis'], 'no_model_call')
            fixed = await run("fix", FixtureModel(json.dumps({"summary": "TEST FIXTURE: broker addition", "files": [
                {"path": "app.py", "content": "def add(a,b):\n    return a + b\n"}]})),
                ci_command=["python", "-c", "import app; assert app.add(2,3)==5"])
            self.assertEqual(fixed["checked_sha"], fixed["result_sha"])
            self.assertTrue(fixed["ci"]["passed"])
            review = await run("review", FixtureModel("TEST FIXTURE: app.py:2 addition reviewed without external model."),
                               pr_number=int(fixed["pr_url"].rstrip("/").split("/")[-1]))
            self.assertTrue(review["comment_url"])


if __name__ == "__main__":
    unittest.main()
