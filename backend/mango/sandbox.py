"""Trusted host runner. Job containers have no network, host mounts or credentials."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import subprocess
import uuid
from pathlib import PurePosixPath

from .provider import redact
from .snapshot_entries import unpack


BOOTSTRAP = r'''
import base64,json,os,pathlib,stat,subprocess,sys
d=json.load(sys.stdin)
root=pathlib.Path('/work')
for p,v in d['files'].items():
    (root/p).parent.mkdir(parents=True,exist_ok=True)
    if isinstance(v,str):
        (root/p).write_bytes(v.encode('utf8'))
        (root/p).chmod(0o644)
    else:
        (root/p).write_bytes(base64.b64decode(v['base64'],validate=True))
        (root/p).chmod(0o755 if v['mode']=='100755' else 0o644)
code=subprocess.run(d['command'],cwd=root,timeout=d['timeout']).returncode
artifacts=[]
total=0
directory=root/'.mango-artifacts'
try:
    directory_fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
except OSError:
    directory_fd=None
if directory_fd is not None:
    for name in sorted(os.listdir(directory_fd))[:64]:
        if len(artifacts)>=8: break
        try:
            fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory_fd)
            with os.fdopen(fd,'rb') as f:
                info=os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size>16384: continue
                content=f.read(16385)
            if len(content)>16384 or total+len(content)>32768: continue
            total+=len(content)
            artifacts.append({'name':name,'size':len(content),'base64':base64.b64encode(content).decode()})
        except OSError: pass
    os.close(directory_fd)
print('\n'+d['marker']+json.dumps(artifacts),flush=True)
sys.exit(code)
'''


def parse_artifacts(tail, marker):
    """Treat all job output as untrusted; enforce limits again on the host."""
    try:
        encoded = tail.rsplit(marker, 1)[1].splitlines()[0]
        items = json.loads(encoded)
        if not isinstance(items, list) or len(items) > 8:
            return []
        total = 0
        for item in items:
            if not isinstance(item, dict) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", item.get('name', '')):
                return []
            content = base64.b64decode(item['base64'], validate=True)
            total += len(content)
            if len(content) > 16384 or total > 32768:
                return []
            item['size'] = len(content)
        return [{key: item[key] for key in ('name', 'size', 'base64')} for item in items]
    except (ValueError, TypeError, KeyError, IndexError):
        return []


def validate_path(path: str) -> str:
    p = PurePosixPath(path)
    if not path or "\\" in path or "\x00" in path or p.is_absolute() or any(part in ("..", ".git") for part in p.parts):
        raise ValueError("Unsafe repository path")
    if any(part.lower().startswith(".env") or part.lower() in (".ssh", "id_rsa", "id_ed25519", "credentials") for part in p.parts) or p.suffix.lower() in (".pem", ".key", ".p12"):
        raise ValueError("Secret paths are excluded")
    return str(p)


class Sandbox:
    def __init__(self, image=None, docker=None, timeout=120, worker_id=None, runtime="python"):
        if runtime not in ("python", "node", "go"):
            raise ValueError("Unsupported CI runtime")
        self.runtime = runtime
        self.image = image or (os.getenv("SANDBOX_IMAGE") if runtime == "python" else os.getenv("MANGO_CI_" + runtime.upper() + "_IMAGE"))
        if not self.image or not re.fullmatch(r"(?:[A-Za-z0-9_./:-]+@)?sha256:[0-9a-f]{64}", self.image):
            raise ValueError("CI runtime requires an operator-configured immutable image digest")
        self.docker = docker or os.getenv("DOCKER_BIN", "docker")
        self.timeout = timeout
        self.worker_id = worker_id or os.getenv("WORKER_ID", socket.gethostname())
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", self.worker_id):
            raise ValueError("Invalid worker identity")

    async def cleanup_orphans(self):
        """Startup only, under a single-controller-per-WORKER_ID deployment contract."""
        output = await self._command("ps", "-aq", "--filter", "label=mango-code.sandbox=true", "--filter", "label=mango-code.worker=" + self.worker_id)
        containers = output.decode().split()
        if containers:
            if any(not re.fullmatch(r"[0-9a-f]{12,64}", value) for value in containers):
                raise RuntimeError("Invalid Docker container identity")
            await self._command("rm", "-f", *containers)
        return len(containers)

    async def _command(self, *args, data=None):
        proc = await asyncio.create_subprocess_exec(self.docker, *args, stdin=asyncio.subprocess.PIPE if data else asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            out, err = await asyncio.wait_for(proc.communicate(data), 30)
        except BaseException:
            proc.kill()
            await proc.wait()
            raise
        if proc.returncode:
            raise RuntimeError("Sandbox lifecycle command failed: " + redact(err.decode(errors="replace")[:1000]))
        return out

    async def run(self, files: dict[str, str], command: list[str], sha: str, cancelled=None) -> dict:
        if not command or len(command) > 32 or any(not isinstance(x, str) or len(x) > 4096 for x in command):
            raise ValueError("Invalid CI command")
        if sum(len(unpack(x)[0]) for x in files.values()) > 8 * 1024 * 1024 or len(files) > 512:
            raise ValueError("Source exceeds sandbox limit")
        name = "mango-job-" + uuid.uuid4().hex
        # Source arrives through stdin, extracted by fixed trusted code. No host bind mounts.
        marker = "MANGO_ARTIFACTS_" + uuid.uuid4().hex + ":"
        payload = json.dumps({"files": {validate_path(p): value for p, value in files.items()}, "command": command, "timeout": int(self.timeout), "marker": marker}).encode()
        args = ["run", "--pull=never", "--name", name, "--label", "mango-code.sandbox=true", "--label", "mango-code.worker=" + self.worker_id, "--rm", "-i", "--network", "none", "--read-only",
                "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "64",
                "--memory", "768m" if self.runtime == "go" else "256m", "--memory-swap", "768m" if self.runtime == "go" else "256m", "--cpus", "1", "--ulimit", "nofile=128:128",
                "--tmpfs", "/work:rw,nosuid,nodev," + ("exec,size=268435456" if self.runtime == "go" else "noexec,size=67108864") + ",uid=65534,gid=65534,mode=0700",
                "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16777216,uid=65534,gid=65534,mode=0700",
                "--workdir", "/work", "--env", "PYTHONDONTWRITEBYTECODE=1", "--log-driver", "none",
                self.image, "python", "-I", "-c", BOOTSTRAP]
        proc = await asyncio.create_subprocess_exec(self.docker, *args, stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        output = bytearray()
        tail = bytearray()
        async def drain():
            while chunk := await proc.stdout.read(8192):
                tail.extend(chunk)
                del tail[:-65536]
                if len(output) < 65536:
                    output.extend(chunk[:65536-len(output)])
        reader = asyncio.create_task(drain())
        try:
            proc.stdin.write(payload)
            await proc.stdin.drain()
            proc.stdin.close()
            started = asyncio.get_running_loop().time()
            while proc.returncode is None:
                if cancelled and await cancelled():
                    raise asyncio.CancelledError()
                if asyncio.get_running_loop().time() - started > self.timeout:
                    raise TimeoutError("CI execution timed out")
                await asyncio.sleep(0.2)
            await reader
            return {"sha": sha, "command": command, "exit_code": proc.returncode,
                    "passed": proc.returncode == 0, "log": redact(output.decode(errors="replace").split(marker)[0].rstrip()), "log_truncated": len(output) >= 65536,
                    "artifacts": parse_artifacts(tail.decode(errors="replace"), marker)}
        finally:
            try:
                await self._command("rm", "-f", name)
            except Exception:
                # --rm usually removed an exited container already. Failed removal of a live job is fatal.
                if proc.returncode is None:
                    raise RuntimeError("Could not terminate sandbox; operator cleanup required")
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
                await reader
