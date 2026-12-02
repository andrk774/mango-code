"""Bounded exact-commit snapshots. Reject unsupported entries rather than omit them."""
import base64
import re
from .sandbox import validate_path
from .provider import redact


async def snapshot(client, repo, sha):
    if not re.fullmatch(r'[0-9a-f]{40,64}',sha):
        raise ValueError('Exact commit required')
    tree=await client.request('GET',f'/repos/{repo}/git/trees/{sha}',params={'recursive':True})
    if tree.get('truncated'):
        raise ValueError('Repository tree exceeds snapshot limit')
    files={}; size=0
    for entry in tree['tree']:
        if entry['type']=='tree':
            continue
        if entry['type']!='blob' or entry.get('mode') not in ('100644','100755'):
            raise ValueError('Symlinks and submodules are not supported in isolated snapshots')
        path=validate_path(entry['path'])
        if len(files)>=512 or entry.get('size',0)>1_000_000:
            raise ValueError('Snapshot file limit exceeded')
        blob=await client.request('GET',f"/repos/{repo}/git/blobs/{entry['sha']}")
        raw=base64.b64decode(''.join(blob['content'].split()),validate=True)
        if len(raw)>1_000_000 or path in files:
            raise ValueError('Snapshot file size or duplicate path limit exceeded')
        size+=len(raw)
        if size>8*1024*1024:
            raise ValueError('Snapshot exceeds 8 MiB')
        text=raw.decode('utf-8',errors='replace')
        if text.startswith('version https://git-lfs.github.com/spec/v1'):
            raise ValueError('LFS objects require an explicit authenticated materialization path')
        if redact(text,(getattr(client,'token',''),))!=text:
            raise ValueError('Potential secret in repository snapshot')
        try: plain=raw.decode('utf8')
        except UnicodeError: plain=None
        files[path]=plain if plain is not None and '\x00' not in plain and entry['mode']=='100644' else {'base64':base64.b64encode(raw).decode(),'mode':entry['mode']}
    return files
