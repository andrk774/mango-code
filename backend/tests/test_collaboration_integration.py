"""Real Gitea permission checks + isolated PostgreSQL room revisions."""
import os
import uuid
import pytest
from test_api_integration import environment, client

pytestmark = pytest.mark.skipif(os.getenv('RUN_INTEGRATION') != '1', reason='Requires real Gitea/PostgreSQL fixture')
HEADERS = {'X-Mango-Request': '1'}

def test_room_collaboration_versions_permissions_and_repository_scope(client, environment):
    base = '/api/collaboration/' + environment['repo'] + '/rooms'
    rid = str(uuid.uuid4())
    created = client.post(base, json={'id':rid, 'title':'Disposable collaboration acceptance'}, headers=HEADERS)
    assert created.status_code == 201, created.text
    room = base + '/' + rid
    initial = client.get(room).json()
    assert initial['can_edit'] is True
    # Two participants read the same version. Exactly one may commit it.
    version = initial['code_version']
    a = {'version':version, 'code':'print("first participant")', 'language':'python'}
    b = {'version':version, 'code':'print("second participant")', 'language':'python'}
    assert client.put(room+'/code', json=a, headers=HEADERS).status_code == 200
    assert client.put(room+'/code', json=b, headers=HEADERS).status_code == 409
    assert client.get(room).json()['code'] == a['code']
    # Code and diagram revisions are independent.
    diagram = {'nodes':[{'id':'node_a','kind':'process','label':'API','x':100,'y':100},
                        {'id':'node_b','kind':'database','label':'DB','x':400,'y':100}],
               'edges':[{'id':'edge_a','source':'node_a','target':'node_b','label':'writes'}]}
    changed = client.put(room+'/diagram', json={'version':initial['diagram_version'], 'diagram':diagram}, headers=HEADERS)
    assert changed.status_code == 200, changed.text
    assert client.put(room+'/diagram', json={'version':initial['diagram_version'], 'diagram':diagram}, headers=HEADERS).status_code == 409
    saved = client.get(room).json()
    assert saved['diagram'] == diagram and saved['code'] == a['code']
    invalid = {**diagram, 'edges':[{'id':'bad','source':'node_a','target':'missing'}]}
    assert client.put(room+'/diagram', json={'version':saved['diagram_version'],'diagram':invalid}, headers=HEADERS).status_code == 422
    assert client.put(room+'/code', json={**a,'version':saved['code_version'],'code':'x'*100001}, headers=HEADERS).status_code == 422
    assert client.put(room+'/code', json={**a,'version':saved['code_version']}).status_code == 403  # CSRF header
    # Read collaborator can see shared data but cannot overwrite it.
    client.post('/api/session',json={'token':environment['reader']['token']},headers=HEADERS)
    read = client.get(room)
    assert read.status_code == 200, read.text
    assert read.json()['can_edit'] is False and read.json()['code'] == a['code']
    assert client.put(room+'/code',json={**a,'version':saved['code_version']},headers=HEADERS).status_code == 403
    assert client.post(base,json={'id':str(uuid.uuid4()),'title':'Forbidden'},headers=HEADERS).status_code == 403
    # Unrelated repository/account cannot read or write the room.
    client.post('/api/session',json={'token':environment['outsider']['token']},headers=HEADERS)
    assert client.get(room).status_code in (403,404)
    assert client.put(room+'/code',json={**a,'version':saved['code_version']},headers=HEADERS).status_code in (403,404)
