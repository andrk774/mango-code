"""Build patched trusted CI runtimes and optionally configure their immutable IDs."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[1]


def pin(docker,tag):
    identity=subprocess.check_output([docker,'image','inspect',tag,'--format','{{.Id}}'],text=True).strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',identity):
        raise RuntimeError('Unexpected image identity')
    repository=tag.rsplit(':',1)[0]
    subprocess.run([docker,'tag',identity,repository+':locked-'+identity.split(':')[1]],check=True)
    return identity


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker',default=os.getenv('DOCKER_BIN','docker'))
    parser.add_argument('--configure',action='store_true',help='Atomically update only runtime image IDs in existing .env')
    args=parser.parse_args()
    env_file=ROOT/'.env'
    if args.configure and not env_file.is_file():
        parser.error('Run setup.py first; an existing .env is required')
    images={}
    # Keep the previously configured index reachable before replacing mutable build tags.
    if env_file.exists():
        previous=dict(line.split('=',1) for line in env_file.read_text(encoding='utf8').splitlines() if '=' in line and not line.startswith('#'))
        for runtime,key in (('python','SANDBOX_IMAGE'),('node','MANGO_CI_NODE_IMAGE'),('go','MANGO_CI_GO_IMAGE')):
            old=previous.get(key,'')
            if re.fullmatch(r'sha256:[0-9a-f]{64}',old) and subprocess.run([args.docker,'image','inspect',old],capture_output=True).returncode==0:
                subprocess.run([args.docker,'tag',old,'mango-code-ci-'+runtime+':locked-'+old.split(':')[1]],check=True)
    for runtime,key in (('python','SANDBOX_IMAGE'),('node','MANGO_CI_NODE_IMAGE'),('go','MANGO_CI_GO_IMAGE')):
        revision='r5' if runtime=='node' else 'r4'
        tag='mango-code-ci-'+runtime+':security-20261224-'+revision
        subprocess.run([args.docker,'build','--provenance=false','-t',tag,'-f','deploy/ci/'+runtime+'.Dockerfile','.'],cwd=ROOT,check=True)
        identity=pin(args.docker,tag)
        subprocess.run([args.docker,'run','--rm','--pull=never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',identity,'python','--version'],check=True)
        images[key]=identity
    if args.configure:
        lines=[line for line in env_file.read_text(encoding='utf8').splitlines() if line.split('=',1)[0] not in images]
        lines.extend(k+'='+v for k,v in images.items())
        temporary=env_file.with_name('.env.runtime-'+uuid.uuid4().hex)
        try:
            fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w',encoding='utf8',newline='\n') as stream:stream.write('\n'.join(lines)+'\n')
            os.replace(temporary,env_file)
        finally:
            temporary.unlink(missing_ok=True)
    print(json.dumps({'images':images,'configured':args.configure,'note':'Restart the idle worker to load new IDs; no model request sent.'},indent=2))


if __name__=='__main__':main()
