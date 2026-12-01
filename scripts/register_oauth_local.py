"""Register local OAuth application using explicit test credentials; never print secrets."""
import json
from pathlib import Path
import httpx
root=Path(__file__).resolve().parents[1]
path=root/'.runtime/oauth-application.json'
if path.exists():
    raise SystemExit('Local OAuth application fixture already exists; reuse it.')
credentials=json.loads((root/'.runtime/admin-integration.json').read_text())
with httpx.Client(base_url='http://localhost:3300/api/v1',headers={'Authorization':'token '+credentials['token']}) as client:
    response=client.post('/user/applications/oauth2',json={'name':'Mango Code local','redirect_uris':['http://localhost:8088/auth/gitea/callback'],'confidential_client':True})
    response.raise_for_status()
    data=response.json()
path.write_text(json.dumps(data),encoding='utf-8')
print('Local OAuth application registered; credentials saved in ignored .runtime/oauth-application.json')
