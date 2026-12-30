# MCP integration

The application exposes four read-only tools through Streamable HTTP at `/mcp/`. Tools use the same tenant and document checks as the browser API.

| Tool | Inputs |
| --- | --- |
| `document_search` | `query`, optional `equipment_code` |
| `equipment_lookup` | `code` |
| `maintenance_history` | `code` |
| `document_comparison` | Document IDs `first` and `second` for two revisions of the same document |

Sign in to the app through OIDC or a disposable synthetic demo instance. From an authenticated client, make a same-origin `POST /api/mcp/token`. The returned bearer grant lives for 15 minutes, is stored hashed in Redis, and stops working when the parent web session is revoked. The application rechecks current membership on tool calls. The MCP client sets an Authorization header and uses the returned endpoint. This is manually provisioned bearer authentication and does not implement MCP OAuth discovery or dynamic client registration.

```py
import asyncio
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def run():
    headers = {"Authorization": f"Bearer {os.environ['KNOWLEDGE_MCP_TOKEN']}"}
    async with (
        httpx.AsyncClient(headers=headers, timeout=30) as http,
        streamable_http_client("http://localhost:3000/mcp/", http_client=http) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        print([tool.name for tool in tools.tools])
        record = await session.call_tool("equipment_lookup", {"code": "M-204"})
        print(record.structuredContent)


asyncio.run(run())
```

See the live test in [test_live.py](../backend/tests/test_live.py) for an authenticated request, an MCP SDK round trip, and revocation on logout.
