"""Offline encrypted backup for the closed pilot (maximum 512 MiB plaintext).

Requires cryptography and a separate Fernet key file; never prints credentials.
Stops only this Compose project's writers and restores their previous state.
The separate worker must be drained/stopped by its operator first.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 512 * 1024 * 1024


def run(command, **kwargs):
    return subprocess.run(command, check=True, cwd=ROOT, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker', default='docker')
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--deployment', choices=('development', 'server'), default='development')
    parser.add_argument('--worker-stopped', action='store_true', required=True)
    args = parser.parse_args()
    cipher = Fernet(args.key_file.read_bytes().strip())
    if args.output.exists():
        raise SystemExit('Refusing to replace an existing backup')
    compose = [args.docker, 'compose', '-f', 'compose.yml', '-f', f'compose.{args.deployment}.yml']
    services = run(compose + ['ps', '--services', '--status', 'running'], capture_output=True, text=True).stdout.split()
    writers = [name for name in ('api', 'gitea') if name in services]
    if writers:
        run(compose + ['stop', *writers])
    try:
        with tempfile.TemporaryDirectory(prefix='mango-backup-') as tmp:
            work = Path(tmp)
            for database in ('gitea', 'mango'):
                with (work / f'{database}.dump').open('wb') as stream:
                    run(compose + ['exec', '-T', 'db', 'pg_dump', '-U', 'postgres', '-Fc', database], stdout=stream)
            container = run(compose + ['ps', '-a', '-q', 'gitea'], capture_output=True, text=True).stdout.strip()
            if not container:
                raise RuntimeError('Gitea container has not been created')
            # Preserve Linux modes and ownership even when the host is Windows.
            with (work / 'gitea-data.tar').open('wb') as stream:
                run([args.docker, 'cp', f'{container}:/data', '-'], stdout=stream)
            members = [p for p in work.rglob('*') if p.is_file()]
            if sum(p.stat().st_size for p in members) > LIMIT:
                raise RuntimeError('Pilot backup exceeds 512 MiB; use a streaming encrypted backup system')
            files = {}
            for path in members:
                with path.open('rb') as stream:
                    files[str(path.relative_to(work))] = hashlib.file_digest(stream, 'sha256').hexdigest()
            (work / 'manifest.json').write_text(json.dumps({
                'format': 1, 'created': datetime.now(timezone.utc).isoformat(), 'files': files,
                'notes': 'Requires separately stored .env and backup encryption key.'
            }, indent=2), encoding='utf-8')
            archive = work / 'state.tar'
            with tarfile.open(archive, 'w') as tar:
                for name in ('gitea.dump', 'mango.dump', 'gitea-data.tar', 'manifest.json'):
                    tar.add(work / name, arcname=name)
            if archive.stat().st_size > LIMIT:
                raise RuntimeError('Pilot backup exceeds 512 MiB; use a streaming encrypted backup system')
            args.output.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(cipher.encrypt(archive.read_bytes()))
            print('Encrypted backup created; restoration still requires verification.')
    finally:
        if writers:
            run(compose + ['start', *writers])


if __name__ == '__main__':
    main()
