"""Refresh only the generated test owner token; never print credentials."""
import json
import os
from pathlib import Path
import secrets
import subprocess
root=Path(__file__).resolve().parents[1]
path=root/'.runtime/integration.json'
data=json.loads(path.read_text())
docker=Path(os.environ['LOCALAPPDATA'])/'Programs/DockerDesktop/resources/bin/docker.exe'
result=subprocess.run([str(docker),'compose','exec','-T','--user','git','gitea','gitea','admin','user','generate-access-token','--username',data['owner']['login'],'--token-name','review-test-'+secrets.token_hex(4),'--scopes','write:repository,write:user,write:issue','--raw'],cwd=root,text=True,capture_output=True,check=True)
data['owner']['token']=result.stdout.strip()
path.write_text(json.dumps(data))
print('Updated test owner scope; credential withheld')
