"""Create a dedicated test administrator; keep credentials out of output/Git."""
import json
import os
from pathlib import Path
import secrets
import subprocess

root=Path(__file__).resolve().parents[1]
path=root/'.runtime/admin-integration.json'
if path.exists():
    raise SystemExit('Test administrator fixture already exists; reuse it.')
docker=Path(os.environ.get('LOCALAPPDATA',''))/'Programs/DockerDesktop/resources/bin/docker.exe'
binary=str(docker) if docker.exists() else 'docker'
login='test-admin-'+secrets.token_hex(4)
password=secrets.token_urlsafe(32)
command=[binary,'compose','exec','-T','--user','git','gitea']
created=subprocess.run(command+['sh','-c','IFS= read -r password; exec gitea admin user create --username "$1" --email "$2" --password "$password" --admin --must-change-password=false','sh',login,login+'@example.invalid'],input=password+'\n',text=True,capture_output=True,cwd=root)
if created.returncode:
    raise SystemExit('Cannot create test administrator; output withheld')
token=subprocess.run(command+['gitea','admin','user','generate-access-token','--username',login,'--token-name','access-integration','--scopes','write:admin,write:user,write:repository,write:issue','--raw'],text=True,capture_output=True,cwd=root,check=True).stdout.strip()
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps({'login':login,'token':token}))
print('Dedicated test administrator created. Credentials saved only in ignored .runtime.')
