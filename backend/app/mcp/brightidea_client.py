"""Per-user BrightIdea MCP access over Streamable HTTP with a bearer token.

Each MCP operation (tool listing, tool call) opens its own short-lived Streamable
HTTP session and closes it before returning. This keeps the MCP ClientSession (and
the anyio task group / cancel scope it owns) entirely within a single task, avoiding
the "cancel scope in a different task" failures that occur when a session is created
in one request task and reused from another. The available tools are cached after the
first successful listing so the LLM can see them without reconnecting every turn.
"""

import logging
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.config import settings

logger = logging.getLogger(__name__)

SERVER_NAME = "BrightIdea"


class BrightIdeaConnection:
    """A single user's BrightIdea MCP access, opened fresh per operation."""

    def __init__(self, access_token: str):
        self._access_token = access_token
        self.tools: list[dict] = []

    @asynccontextmanager
    async def _session(self):
        """Open a short-lived, initialized MCP session for one operation."""
        headers = {"Authorization": f"Bearer {self._access_token}"}
        async with streamablehttp_client(settings.brightidea_mcp_url, headers=headers) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session

    async def connect(self) -> None:
        """Validate the token and cache the available tools."""
        async with self._session() as session:
            tools_result = await session.list_tools()
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": f"{SERVER_NAME}__{tool.name}",
                    "description": tool.description or "",
                    "parameters": tool.inputSchema,
                },
            }
            for tool in tools_result.tools
        ]
        logger.info("BrightIdea connected with %d tools", len(self.tools))

    async def call_tool(self, namespaced_name: str, arguments: dict) -> str:
        _, tool_name = namespaced_name.split("__", 1)
        logger.info("BrightIdea tool call: %s args=%s", tool_name, arguments)
        async with self._session() as session:
            result = await session.call_tool(tool_name, arguments)

        # Gather text from every content block (an MCP result may contain several).
        parts: list[str] = []
        for block in result.content or []:
            text = getattr(block, "text", None)
            if text is not None:
                parts.append(text)
            else:
                # Non-text block (image, resource, etc.) — record its type for debugging.
                parts.append(f"[{getattr(block, 'type', 'non-text')} content]")
        combined = "\n".join(parts)

        is_error = getattr(result, "isError", False)
        if is_error:
            logger.warning(
                "BrightIdea tool %s returned isError=True; content=%r", tool_name, combined
            )
        else:
            logger.info(
                "BrightIdea tool %s ok: %d blocks, %d chars; content=%r",
                tool_name,
                len(result.content or []),
                len(combined),
                combined,
            )
        return combined

    async def close(self) -> None:
        """Nothing persistent to close; sessions are per-operation."""
        self.tools = []

