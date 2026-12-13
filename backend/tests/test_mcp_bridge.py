import json
import httpx
import pytest
from mango.mcp_bridge import Bridge, MangoCodeSession


@pytest.mark.asyncio
async def test_mcp_reads_through_session_and_never_exposes_publication_tools():
    calls = []
    token = "fixture-token-for-this-account"
    def transport(request):
        calls.append(request)
        if request.url.path == "/api/session" and request.method == "POST":
            assert json.loads(request.content) == {"token": token}
            return httpx.Response(200, json={"id": 1}, headers={"set-cookie": "mango_session=fixture-session; Path=/"})
        if request.url.path == "/api/tasks":
            assert request.headers["cookie"] == "mango_session=fixture-session"
            return httpx.Response(200, json=[{"state": "queued", "text": token}])
        assert request.method == "DELETE" and request.url.path == "/api/session"
        return httpx.Response(204)
    session = MangoCodeSession("https://code.example", token, httpx.MockTransport(transport))
    bridge = Bridge(session)
    assert (await bridge.handle({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}))["result"]["protocolVersion"] == "2025-11-25"
    listed = await bridge.handle({"jsonrpc":"2.0","id":2,"method":"tools/list"})
    assert {x["name"] for x in listed["result"]["tools"]} == {"mango_tasks", "mango_task", "mango_repositories", "mango_task_handoff"}
    assert all(t["annotations"]["readOnlyHint"] and not t["annotations"]["destructiveHint"] for t in listed["result"]["tools"])
    result = await bridge.handle({"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"mango_tasks"}})
    assert not result["result"]["isError"] and token not in json.dumps(result)
    assert "queued" in json.dumps(result)
    bad = await bridge.handle({"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"create_task"}})
    assert bad["error"]["code"] == -32602
    await session.close()
    assert [c.method for c in calls] == ["POST", "GET", "DELETE"]


@pytest.mark.asyncio
async def test_bad_task_ids_and_unknown_arguments_never_reach_server():
    session = MangoCodeSession("http://127.0.0.1:8088", "fixture-token-for-this-account", httpx.MockTransport(lambda r: pytest.fail("No request expected")))
    bridge = Bridge(session)
    await bridge.handle({"jsonrpc":"2.0","id":1,"method":"initialize"})
    for args in ({"id":"../another"}, {"id":"a"*32,"repo":"outside"}):
        result = await bridge.handle({"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"mango_task","arguments":args}})
        assert "error" in result
    assert await bridge.handle({"jsonrpc":"2.0","method":"notifications/initialized"}) is None
    await session.close()
