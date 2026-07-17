"""Per-request tool provider that aggregates tools from multiple MCP backends.

Combines the process-wide shared MCP servers (mist-cloud, filesystem) with the
current user's personal BrightIdea connection, and dispatches each tool call to the
backend that owns it. Built fresh per response so newly-authorized tools appear
without reconnecting the WebSocket.
"""

import logging

from app.mcp.brightidea_client import BrightIdeaConnection
from app.mcp.client import MCPManager

logger = logging.getLogger(__name__)


class ToolProvider:
    def __init__(self, shared: MCPManager, brightidea: BrightIdeaConnection | None):
        self._shared = shared
        self._brightidea = brightidea

    def get_tools(self) -> list[dict] | None:
        tools: list[dict] = []
        shared = self._shared.get_tools_for_llm()
        if shared:
            tools.extend(shared)
        if self._brightidea:
            tools.extend(self._brightidea.tools)
        return tools or None

    async def call_tool(self, namespaced_name: str, arguments: dict) -> str:
        server_name = namespaced_name.split("__", 1)[0]
        if self._brightidea and server_name == "BrightIdea":
            return await self._brightidea.call_tool(namespaced_name, arguments)
        return await self._shared.call_tool(namespaced_name, arguments)
