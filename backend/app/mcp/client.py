"""MCP client manager — loads MCP server configs and connects to them."""

import json
import logging
import os
import re
from contextlib import AsyncExitStack
from pathlib import Path

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

from app.config import settings

load_dotenv(override=True)

logger = logging.getLogger(__name__)


class MCPManager:
    def __init__(self):
        self.sessions: dict[str, ClientSession] = {}
        self.tools: list[dict] = []
        self._exit_stack = AsyncExitStack()

    async def start(self):
        config_path = Path(settings.mcp_config_path)
        if not config_path.exists():
            logger.warning(f"MCP config not found at {config_path}, skipping MCP setup")
            return

        with open(config_path) as f:
            config = json.load(f)

        for name, server_config in config.get("mcpServers", {}).items():
            try:
                await self._connect_server(name, server_config)
            except Exception as e:
                logger.warning(f"MCP server '{name}' unavailable, skipping: {e}")

    def _expand_env_vars(self, value: str) -> str:
        return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), m.group(0)), value)

    async def _connect_server(self, name: str, server_config: dict):
        async with AsyncExitStack() as stack:
            if server_config.get("type") == "http":
                headers = {
                    key: self._expand_env_vars(value)
                    for key, value in server_config.get("headers", {}).items()
                }
                url = self._expand_env_vars(server_config["url"])
                read_stream, write_stream, _ = await stack.enter_async_context(
                    streamablehttp_client(url, headers=headers)
                )
            else:
                params = StdioServerParameters(
                    command=server_config["command"],
                    args=[self._expand_env_vars(a) for a in server_config.get("args", [])],
                    env=server_config.get("env"),
                )
                read_stream, write_stream = await stack.enter_async_context(stdio_client(params))

            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await session.initialize()
            tools_result = await session.list_tools()
            self._exit_stack.push_async_callback(stack.pop_all().aclose)

        self.sessions[name] = session
        for tool in tools_result.tools:
            self.tools.append({
                "type": "function",
                "function": {
                    "name": f"{name}__{tool.name}",
                    "description": tool.description or "",
                    "parameters": tool.inputSchema,
                },
            })
        logger.info(f"Connected MCP server '{name}' with {len(tools_result.tools)} tools")

    async def call_tool(self, namespaced_name: str, arguments: dict) -> str:
        server_name, tool_name = namespaced_name.split("__", 1)
        session = self.sessions[server_name]
        logger.info("MCP tool call: %s.%s args=%s", server_name, tool_name, arguments)
        result = await session.call_tool(tool_name, arguments)
        parts = [
            b.text if getattr(b, "text", None) is not None else f"[{getattr(b, 'type', 'non-text')} content]"
            for b in (result.content or [])
        ]
        combined = "\n".join(parts)
        if getattr(result, "isError", False):
            logger.warning(
                "MCP tool %s.%s returned isError=True; content=%r",
                server_name,
                tool_name,
                combined,
            )
        else:
            logger.info(
                "MCP tool %s.%s ok: %d blocks, %d chars; content=%r",
                server_name,
                tool_name,
                len(result.content or []),
                len(combined),
                combined,
            )
        return combined

    async def shutdown(self):
        try:
            await self._exit_stack.aclose()
        except Exception as e:
            logger.error(f"Error shutting down MCP sessions: {e}")
        self.sessions.clear()
        self.tools.clear()

    def get_tools_for_llm(self) -> list[dict]:
        return self.tools if self.tools else None
