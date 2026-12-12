"""MCP stdio: read Mango Code repositories/tasks with an account-scoped session."""
import asyncio
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from mango.mcp_bridge import Bridge, MangoCodeSession


async def main():
    session = MangoCodeSession(os.environ.get("MANGO_CODE_URL", "http://127.0.0.1:8088"), os.environ.get("MANGO_CODE_TOKEN", ""))
    bridge = Bridge(session)
    try:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline, 1024 * 1024 + 1)
            if not line:
                break
            if len(line) > 1024 * 1024:
                raise ValueError("MCP request too large")
            try:
                result = await bridge.handle(json.loads(line))
            except (ValueError, TypeError):
                result = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            if result is not None:
                print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        await session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:
        print("Mango Code MCP stopped. Verify configuration and service access; remote session may remain until expiry.", file=sys.stderr)
        sys.exit(1)
