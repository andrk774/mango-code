"""Dedicated HTTP worker; no database access or user Gitea tokens are needed."""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import time

import httpx

from .execution import execute_task
from .provider import Provider, ProviderConfig, redact
from .sandbox import Sandbox
from .inference_metrics import queue_wait_ms

log = logging.getLogger("mango.worker")


def redact_result(value, secrets):
    if isinstance(value, str):
        return redact(value, secrets)
    if isinstance(value, dict):
        return {key: redact_result(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_result(item, secrets) for item in value]
    return value


class BrokerGitea:
    token = ""

    def __init__(self, client, task_id, lease):
        self.client = client
        self.path = f"/internal/tasks/{task_id}"
        self.headers = {"X-Task-Lease": lease}

    async def call(self, op, *args, **kwargs):
        response = await self.client.post(self.path + "/gitea", headers=self.headers,
                                          json={"op": op, "args": list(args), "kwargs": kwargs})
        if response.status_code in (401, 403, 409):
            raise PermissionError("Task lease or repository permission revoked")
        if response.status_code >= 400:
            raise RuntimeError(f"Repository broker returned HTTP {response.status_code}")
        return response.json()["value"]

    async def request(self, method, path, **kwargs):
        return await self.call("request", method, path, **kwargs)

    async def repo(self, name):
        return await self.call("repo", name)

    async def file(self, repo, path, sha):
        return await self.call("file", repo, path, sha)

    async def pull(self, repo, number):
        return await self.call("pull", repo, number)

    async def diff(self, repo, number):
        return await self.call("diff", repo, number)

    async def snapshot(self, repo, sha):
        return await self.call('snapshot', repo, sha)


async def process_claim(client, claim, provider=None):
    execution_started = time.monotonic()
    task = claim["task"]
    task_id = str(task["id"])
    lease = claim.get("lease_token") or task["lease_token"]
    broker = BrokerGitea(client, task_id, lease)
    stopped = asyncio.Event()
    async def cancelled():
        return stopped.is_set()
    configured_provider = provider
    execution = pulse = None
    async def heartbeat():
        while not execution.done():
            try:
                response = await client.post(broker.path + "/heartbeat", headers=broker.headers)
                if response.status_code != 200 or response.json().get("cancelled"):
                    stopped.set()
                    execution.cancel()
                    return
            except (httpx.HTTPError, ValueError):
                # Fail closed on broker loss; do not continue an unfenced external operation.
                stopped.set()
                execution.cancel()
                return
            await asyncio.sleep(10)
    state, result, error = "failed", None, None
    try:
        # Validate setup before scheduling any task or model side effects.
        try:
            timeout = int(os.getenv("TASK_TIMEOUT", "600"))
            if timeout <= 0:
                raise ValueError
        except ValueError:
            raise ValueError("TASK_TIMEOUT must be a positive integer") from None
        if configured_provider is None and task.get('kind') != 'ci':
            configured_provider = Provider(ProviderConfig.from_env().for_task(task))
        execution = asyncio.create_task(execute_task(task, broker, configured_provider, cancelled))
        pulse = asyncio.create_task(heartbeat())
        result = await asyncio.wait_for(execution, timeout=timeout)
        state = "succeeded"
    except asyncio.CancelledError:
        state, error = "cancelled", "Task cancelled or lease lost"
    except TimeoutError:
        state, error = "timed_out", "Task exceeded execution deadline; model usage may be unknown"
    except Exception as exc:
        # Exception bodies never expose broker requests, headers or credentials.
        state, error = "failed", redact(str(exc), (os.getenv("MODEL_API_KEY", ""), os.getenv("WORKER_TOKEN", "")))[:1000]
    finally:
        pending = [job for job in (execution, pulse) if job is not None]
        for job in pending:
            if not job.done():
                job.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    if execution is None or (result is None and task.get('kind') == 'ci'):
        result = {'estimated_cost_usd': 0.0, 'actual_cost_usd': None, 'cost_basis': 'no_model_call'}
    elif result is None and getattr(getattr(configured_provider, 'config', None), 'kind', None) == 'local':
        result = {'estimated_cost_usd': 0.0, 'actual_cost_usd': None, 'cost_basis': 'local_no_api_charge', 'provider': 'local'}
    if result is not None:
        result['execution_metrics'] = {'execution_ms': round((time.monotonic()-execution_started)*1000), 'stop_reason': state,
                                       'queue_wait_ms': queue_wait_ms(task), 'model_load_ms': None,
                                       'note': 'Queue wait uses broker timestamps; execution includes repository and validation work. Model load is unavailable.'}
        result = redact_result(result, (os.getenv("MODEL_API_KEY", ""), os.getenv("WORKER_TOKEN", "")))
    response = await client.post(broker.path + "/finish", headers=broker.headers, json={"state": state, "result": result, "error": error})
    if response.status_code not in (200, 204, 403, 409):
        raise RuntimeError(f"Task completion rejected: HTTP {response.status_code}")
    log.info("task=%s state=%s completion_http=%s", task_id, state, response.status_code)


async def main():
    token = os.getenv("WORKER_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("Configure a strong WORKER_TOKEN")
    base = os.getenv("API_BASE_URL", "http://api:8010").rstrip("/")
    worker = os.getenv("WORKER_ID", socket.gethostname())
    # Run one controller per stable WORKER_ID. Its prior job containers are never resumed.
    removed = await Sandbox(worker_id=worker).cleanup_orphans()
    log.info("worker=%s removed_orphan_containers=%s", worker, removed)
    async with httpx.AsyncClient(base_url=base, headers={"Authorization": "Bearer " + token},
                                 timeout=30, follow_redirects=False, trust_env=False) as client:
        while True:
            try:
                response = await client.post("/internal/claim", json={"worker": worker})
                if response.status_code != 200:
                    raise RuntimeError(f"Claim returned HTTP {response.status_code}")
                claim = response.json()
                if claim.get("task"):
                    await process_claim(client, claim)
                else:
                    await asyncio.sleep(2)
            except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                log.warning("worker=%s retry=%s", worker, type(exc).__name__)
                await asyncio.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
