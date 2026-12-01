"""Bounded, read-only load probe. Does not claim Origin performance parity."""
import argparse
import asyncio
import json
import time
from pathlib import Path
import httpx
from mango import endpoint

async def probe(base,requests,concurrency):
    semaphore=asyncio.Semaphore(concurrency);latencies=[];codes={}
    async with httpx.AsyncClient(timeout=15,trust_env=False) as client:
        async def one():
            async with semaphore:
                start=time.perf_counter()
                try: code=str((await client.get(base+'/healthz')).status_code)
                except httpx.HTTPError:code='network_error'
                latencies.append((time.perf_counter()-start)*1000);codes[code]=codes.get(code,0)+1
        started=time.perf_counter();await asyncio.gather(*(one() for _ in range(requests)));elapsed=time.perf_counter()-started
    latencies.sort()
    return dict(endpoint='/healthz',requests=requests,concurrency=concurrency,elapsed_seconds=round(elapsed,3),requests_per_second=round(requests/elapsed,2),p50_ms=round(latencies[int((len(latencies)-1)*.5)],2),p95_ms=round(latencies[int((len(latencies)-1)*.95)],2),status_counts=codes,scope='API/database liveness only; no Git/AI/CI throughput claim')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--server',default='http://localhost:8088');p.add_argument('--requests',type=int,default=100);p.add_argument('--concurrency',type=int,default=5);p.add_argument('--output',type=Path);a=p.parse_args()
    if not 1<=a.requests<=1000 or not 1<=a.concurrency<=20:p.error('Limits: requests1..1000, concurrency1..20')
    result=asyncio.run(probe(endpoint(a.server),a.requests,a.concurrency));text=json.dumps(result,indent=2)
    if a.output:a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(text,encoding='utf-8')
    print(text)
    if result['status_counts']!={'200':a.requests}:raise SystemExit(1)
if __name__=='__main__':main()
