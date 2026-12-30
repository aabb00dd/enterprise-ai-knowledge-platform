# MCP integration

The application exposes four read-only tools through Streamable HTTP at `/mcp/`. Tools use the same tenant and document checks as the browser API.

| Tool | Inputs |
| --- | --- |
| `document_search` | `query`, optional `equipment_code` |
| `equipment_lookup` | `code` |
| `maintenance_history` | `code` |
| `document_comparison` | Document IDs `first` and `second` for two revisions of the same document |

Sign in to the app through OIDC or a disposable synthetic demo instance. From an authenticated client, make a same-origin `POST /api/mcp/token`. The returned bearer grant lasts up to 15 minutes and its lifetime cannot exceed the remaining web session. Redis stores a hash of the bearer token. A sign-out or a detected membership role change revokes the associated web session and its MCP grants.

The client sends the bearer token in the Authorization header and uses the endpoint returned at issuance. Clients need support for manually configured bearer credentials over Streamable HTTP. After upgrading a running instance from a previous release, sign in again to issue fresh role-bound credentials.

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

A smoke run negotiated protocol version `2025-11-25` with the MCP Python SDK. It used live PostgreSQL and Redis and returned the caller's equipment when two workspaces used the same code. A workspace role update invalidated the earlier grant. The test suite also covers an authenticated SDK round trip and revocation on logout. [Live tests](../backend/tests/test_live.py) · [Session and grant tests](../backend/tests/test_access_hardening.py)
