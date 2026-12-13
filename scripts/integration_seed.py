"""Create isolated test accounts/repository; credentials only in ignored .runtime.

Requires the mango-code Compose Gitea. Never uses existing user repositories.
"""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import httpx

root=Path(__file__).resolve().parents[1]
docker=Path(os.environ.get('LOCALAPPDATA',''))/'Programs/DockerDesktop/resources/bin/docker.exe'
binary=str(docker) if docker.exists() else 'docker'

def cli(*args):
    result=subprocess.run([binary,'compose','exec','-T','--user','git','gitea','gitea','admin',*args],cwd=root,capture_output=True,text=True)
    if result.returncode:
        raise RuntimeError('Gitea fixture CLI failed (output withheld)')
    return result.stdout.strip()

stamp=secrets.token_hex(4)
credentials={}
for role in ('owner','reader','outsider'):
    login='test-'+role+'-'+stamp
    password=secrets.token_urlsafe(32)
    cli('user','create','--username',login,'--password',password,'--email',login+'@example.invalid','--must-change-password=false')
    token=cli('user','generate-access-token','--username',login,'--token-name','mango-integration','--scopes','write:repository,write:user,write:issue','--raw')
    credentials[role]={'login':login,'token':token}
owner=credentials['owner']
with httpx.Client(base_url='http://localhost:3300/api/v1',headers={'Authorization':'token '+owner['token']},timeout=30) as c:
    r=c.post('/user/repos',json={'name':'pilot','private':True,'auto_init':True,'default_branch':'main'});r.raise_for_status()
    repo=r.json()['full_name']
    r=c.post('/repos/'+repo+'/contents/app.py',json={'branch':'main','message':'Integration fixture','content':base64.b64encode(b'print("Mango Code smoke test")\n').decode()});r.raise_for_status()
    r=c.post('/repos/'+repo+'/contents/AGENTS.md',json={'branch':'main','message':'Project rules fixture','content':base64.b64encode(b'Keep changes small and explain validation.\n').decode()});r.raise_for_status()
    r=c.put('/repos/'+repo+'/collaborators/'+credentials['reader']['login'],json={'permission':'read'});r.raise_for_status()
    r=c.post('/repos/'+repo+'/branch_protections',json={'branch_name':'main','enable_push':False,'enable_force_push':False,'enable_approvals_whitelist':False,'required_approvals':1,'block_on_rejected_reviews':True,'block_on_outdated_branch':True});r.raise_for_status()
    credentials['repo']=repo
(root/'.runtime').mkdir(exist_ok=True)
(root/'.runtime'/'integration.json').write_text(json.dumps(credentials),encoding='utf-8')
print('Created three isolated test accounts, private pilot repository and protected main; credentials withheld.')
