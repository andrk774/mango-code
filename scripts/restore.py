"""Restore only into a new Compose project; never overwrite existing volumes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker', default='docker')
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--backup', type=Path, required=True)
    parser.add_argument('--project', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'mango-restore-[a-z0-9-]{1,40}', args.project):
        raise SystemExit('Project must be a new mango-restore-* name')
    def run(cmd, **kwargs):
        return subprocess.run(cmd, cwd=ROOT, check=True, **kwargs)
    existing = run([args.docker, 'volume', 'ls', '-q', '--filter', f'label=com.docker.compose.project={args.project}'], capture_output=True, text=True).stdout.strip()
    if existing:
        raise SystemExit('Target project already has volumes; refusing to overwrite')
    compose = [args.docker, 'compose', '-p', args.project, '-f', 'compose.yml']
    with tempfile.TemporaryDirectory(prefix='mango-restore-') as tmp:
        work = Path(tmp)
        payload = Fernet(args.key_file.read_bytes().strip()).decrypt(args.backup.read_bytes())
        archive = work / 'state.tar'
        archive.write_bytes(payload)
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter='data')
        manifest = json.loads((work / 'manifest.json').read_text(encoding='utf-8'))
        for name, expected in manifest['files'].items():
            path = (work / name).resolve()
            if not path.is_relative_to(work.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise RuntimeError('Backup integrity check failed')
        run(compose + ['up', '-d', 'db'])
        for attempt in range(60):
            result = subprocess.run(compose + ['exec', '-T', 'db', 'pg_isready', '-U', 'postgres'], cwd=ROOT, capture_output=True)
            if result.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError('Restore database did not become ready')
        for database in ('gitea', 'mango'):
            with (work / f'{database}.dump').open('rb') as stream:
                run(compose + ['exec', '-T', 'db', 'pg_restore', '-U', 'postgres', '--exit-on-error', '-d', database], stdin=stream)
        run(compose + ['create', 'gitea'])
        container = run(compose + ['ps', '-a', '-q', 'gitea'], capture_output=True, text=True).stdout.strip()
        with (work / 'gitea-data.tar').open('rb') as stream:
            run([args.docker, 'cp', '-a', '-', f'{container}:/'], stdin=stream)
        print(f'Restored to isolated project {args.project}; no host ports opened. Verify database records and Git object IDs before promotion.')


if __name__ == '__main__':
    main()
