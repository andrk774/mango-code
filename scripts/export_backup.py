"""Copy an encrypted backup to a separately mounted destination and verify bytes.
No plaintext or encryption key is transferred. No delete/retention is implicit.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def publish(source,destination):
    source=Path(source).resolve(strict=True);destination=Path(destination).resolve(strict=True)
    if not destination.is_dir() or source.suffix!='.fernet':raise ValueError('Require encrypted .fernet file and existing destination directory')
    target=destination/source.name
    if target.exists():
        if digest(target)==digest(source):return {'file':target.name,'sha256':digest(source),'already_present':True}
        raise FileExistsError('Destination differs; refusing overwrite')
    fd,name=tempfile.mkstemp(prefix='.mango-backup-',dir=destination)
    staged=Path(name)
    try:
        with os.fdopen(fd,'wb') as out,source.open('rb') as inp:
            shutil.copyfileobj(inp,out,1024*1024);out.flush();os.fsync(out.fileno())
        expected=digest(source)
        if digest(staged)!=expected:raise OSError('Transfer verification failed')
        # Same-filesystem hard link publishes fully flushed bytes atomically and
        # fails if another exporter has created the target. No overwrite fallback.
        os.link(staged,target)
        if digest(target)!=expected:raise OSError('Destination verification failed')
        return {'file':target.name,'sha256':expected,'already_present':False}
    finally:staged.unlink(missing_ok=True)


def main():
    import json
    p=argparse.ArgumentParser(description=__doc__)
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--source',type=Path)
    source.add_argument('--source-directory',type=Path,help='Export newest .fernet archive, preserving its unique name')
    p.add_argument('--destination',type=Path,required=True);a=p.parse_args()
    selected=a.source
    if a.source_directory:
        candidates=list(a.source_directory.glob('*.fernet'))
        if not candidates:p.error('No completed encrypted backups found')
        selected=max(candidates,key=lambda x:x.stat().st_mtime)
    print(json.dumps(publish(selected,a.destination)))
if __name__=='__main__':main()
