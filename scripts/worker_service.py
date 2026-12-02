"""Single-controller worker with bounded logs and restart after runtime failures."""
import asyncio
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import runpy
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def main():
    os.chdir(ROOT)
    runtime=ROOT/'.runtime/worker-service'
    runtime.mkdir(parents=True,exist_ok=True)
    lock=open(runtime/'controller.lock','a+b')
    lock.seek(0);lock.write(b'1');lock.flush();lock.seek(0)
    try:
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        return
    handler=RotatingFileHandler(runtime/'worker.log',maxBytes=2_000_000,backupCount=3,encoding='utf8')
    logging.basicConfig(handlers=[handler],level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    os.environ.setdefault('WORKER_ID','mango-code-local')
    os.environ.setdefault('PGCONNECT_TIMEOUT','5')
    docker=Path(os.getenv('LOCALAPPDATA',''))/'Programs/DockerDesktop/resources/bin/docker.exe'
    if docker.is_file():
        os.environ.setdefault('DOCKER_BIN',str(docker))
        os.environ['PATH']=str(docker.parent)+os.pathsep+os.environ.get('PATH','')
    (runtime/'pid').write_text(str(os.getpid()),encoding='ascii')
    try:
        while True:
            try:
                sys.argv=[str(ROOT/'scripts/start_local.py'),'worker']
                runpy.run_path(sys.argv[0],run_name='__main__')
            except (KeyboardInterrupt,SystemExit):
                raise
            except Exception as exc:
                logging.error('Worker restarting after %s',type(exc).__name__)
            time.sleep(5)
    finally:
        lock.close()


if __name__=='__main__':
    main()
