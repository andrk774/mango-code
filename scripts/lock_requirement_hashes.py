"""Attach official PyPI archive hashes to exact pins; never choose new versions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import httpx


def main():
    target=Path(__file__).resolve().parents[1]/'backend/requirements-lock.txt'
    pins=re.findall(r'^([A-Za-z0-9_.-]+)==([^\s\\]+)',target.read_text(),re.M)
    if not pins or len({name for name,_ in pins})!=len(pins):
        raise RuntimeError('Expected unique exact dependency pins')
    def hashes(pin):
        name,version=pin
        with httpx.Client(timeout=45,follow_redirects=False,trust_env=False) as client:
            response=client.get(f'https://pypi.org/pypi/{name}/{version}/json')
            response.raise_for_status()
        data=response.json()
        if data['info']['version']!=version:
            raise RuntimeError('Registry version mismatch')
        values=sorted({x['digests']['sha256'] for x in data['urls'] if not x.get('yanked')})
        if not values or any(not re.fullmatch('[a-f0-9]{64}',x) for x in values):
            raise RuntimeError('Missing registry archive hashes')
        return name+'=='+version+' \\\n'+ ' \\\n'.join('    --hash=sha256:'+x for x in values)
    with ThreadPoolExecutor(max_workers=6) as pool:
        lines=list(pool.map(hashes,pins))
    target.write_text('# Exact versions and allowed PyPI archive SHA-256; regenerate with scripts/lock_requirement_hashes.py\n'+'\n'.join(lines)+'\n',encoding='utf8')
    print(f'Locked archive hashes for {len(pins)} unchanged package versions')


if __name__=='__main__': main()
