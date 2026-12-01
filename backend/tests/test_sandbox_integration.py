"""Real Docker checks. Opt in with RUN_DOCKER_TESTS=1 and DOCKER_BIN on Windows."""
import asyncio
import os
import unittest
import uuid

from mango.sandbox import Sandbox


@unittest.skipUnless(os.getenv("RUN_DOCKER_TESTS") == "1", "Requires explicitly enabled real Docker integration")
class SandboxIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart_cleans_only_own_orphans(self):
        worker_id = "test-" + uuid.uuid4().hex
        sandbox = Sandbox(worker_id=worker_id)
        ids = []
        try:
            for identity in (worker_id, worker_id + "-other"):
                container = await sandbox._command("run", "-d", "--network", "none", "--read-only", "--memory", "64m", "--pids-limit", "16",
                    "--label", "mango-code.sandbox=true", "--label", "mango-code.worker=" + identity,
                    sandbox.image, "python", "-c", "import time; time.sleep(60)")
                ids.append(container.decode().strip())
            self.assertEqual(await sandbox.cleanup_orphans(), 1)
            running = await sandbox._command("ps", "-q", "--no-trunc", "--filter", "id=" + ids[1])
            self.assertEqual(running.decode().strip(), ids[1])
            self.assertEqual(await sandbox.cleanup_orphans(), 0)
        finally:
            for container in ids:
                try:
                    await sandbox._command("rm", "-f", container)
                except RuntimeError:
                    pass

    async def test_isolation_network_secrets_and_disk_quota(self):
        source = """import os,socket,pathlib
assert os.getuid()==65534
assert not pathlib.Path('/var/run/docker.sock').exists()
assert not os.getenv('WORKER_TOKEN')
try:
 socket.create_connection(('1.1.1.1',443),timeout=1)
 raise AssertionError('network enabled')
except OSError: pass
try:
 pathlib.Path('/work/too-big').write_bytes(b'x' * (70*1024*1024))
 raise AssertionError('disk quota missing')
except OSError: pass
print('isolated-ok')
"""
        result = await Sandbox(timeout=10).run({"test.py": source}, ["python", "test.py"], "a" * 40)
        self.assertTrue(result["passed"], result["log"])
        self.assertIn("isolated-ok", result["log"])

    async def test_timeout_removes_container(self):
        with self.assertRaises(TimeoutError):
            await Sandbox(timeout=2).run({"wait.py": "import time;time.sleep(60)"}, ["python", "wait.py"], "b" * 40)

    async def test_cancel_removes_container(self):
        count = 0
        async def cancelled():
            nonlocal count
            count += 1
            return count > 2
        with self.assertRaises(asyncio.CancelledError):
            await Sandbox(timeout=20).run({"wait.py": "import time;time.sleep(60)"}, ["python", "wait.py"], "c" * 40, cancelled)


if __name__ == "__main__":
    unittest.main()
