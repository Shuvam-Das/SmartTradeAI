"""
MCP Client Bridge — Connects the Python Trading Agent to External MCP Servers.
Provides a secure, isolated way to use professional financial tools via stdio.
"""

import asyncio
import json
import os
from typing import List, Dict, Any, Optional
try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from langchain_core.tools import StructuredTool
except ImportError:
    ClientSession = None  # type: ignore
    StdioServerParameters = None  # type: ignore
    stdio_client = None  # type: ignore
    StructuredTool = None  # type: ignore
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("mcp_client")


class MCPToolBridge:
    """
    Bridges a single MCP server's tools into the LangChain ecosystem.
    Uses stdio for communication and manages session lifecycle.
    """

    def __init__(self, name: str, command: str, args: List[str], env: Optional[Dict] = None):
        self.name = name
        # Resolve absolute path for the script if it starts with 'backend/'
        processed_args = []
        for arg in args:
            if arg.startswith("backend/"):
                processed_args.append(os.path.abspath(os.path.join(os.getcwd(), arg)))
            else:
                processed_args.append(arg)

        self.params = StdioServerParameters(command=command, args=processed_args, env=env)
        self.tools: List[StructuredTool] = []

    async def initialize(self):
        """Discovers tools from the MCP server and wraps them as LangChain tools."""
        logger.info(f"[MCP] Initializing bridge for {self.name}...")
        try:
            # We connect once to discover tools
            async with stdio_client(self.params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    mcp_tools = await session.list_tools()

                    for t in mcp_tools.tools:
                        # Security Filter: Only allow data/research tools
                        # (External MCP tools should never have order execution capabilities in this system)
                        if any(
                            kw in t.name.lower()
                            for kw in [
                                "order",
                                "trade",
                                "execute",
                                "cancel",
                                "buy",
                                "sell",
                            ]
                        ):
                            logger.warning(
                                f"[SECURITY] Blocking execution-capable tool '{t.name}' from external MCP {self.name}"
                            )
                            continue

                        self.tools.append(self._make_langchain_tool(t.name, t.description, t.inputSchema))

                    logger.info(f"[OK] Discovered {len(self.tools)} secure tools from MCP server {self.name}")
        except Exception as e:
            logger.error(f"[FAIL] Tool discovery failed for {self.name}: {e}")

    def _make_langchain_tool(self, name: str, description: str, schema: Dict) -> StructuredTool:
        """Helper to create a LangChain StructuredTool from MCP tool definition."""

        # Unique name for the agent
        agent_tool_name = f"external_{self.name}_{name.replace('-', '_')}"

        async def call_mcp_tool(**kwargs):
            """Internal wrapper to execute the tool via the MCP stdio session."""
            try:
                async with stdio_client(self.params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool(name, arguments=kwargs)

                        # Process multi-modal content into a clean string for the LLM
                        text_output = []
                        for part in result.content:
                            if hasattr(part, "text"):
                                text_output.append(part.text)
                            elif isinstance(part, dict) and "text" in part:
                                text_output.append(part["text"])

                        return "\n".join(text_output) if text_output else str(result)
            except Exception as e:
                logger.error(f"MCP Tool execution failed ({agent_tool_name}): {e}")
                return f"Error executing external tool: {str(e)}"

        return StructuredTool.from_function(
            func=None,
            coroutine=call_mcp_tool,
            name=agent_tool_name,
            description=description,
        )


class MCPServerManager:
    """Manages multiple MCP server bridges."""

    def __init__(self):
        self.bridges: List[MCPToolBridge] = []
        self._is_initialized = False

    async def initialize(self):
        """Initializes all configured MCP servers."""
        if self._is_initialized:
            return

        if not settings.USE_EXTERNAL_MCP or not settings.EXTERNAL_MCP_SERVERS:
            logger.info("[MCP] External MCP servers disabled in config")
            return

        logger.info("[MCP] Initializing Server Manager...")

        # Config format: name|command|arg1,arg2;name2|command2|arg1,arg2
        configs = settings.EXTERNAL_MCP_SERVERS.split(";")
        for cfg in configs:
            if not cfg or "|" not in cfg:
                continue
            try:
                parts = cfg.split("|")
                if len(parts) < 3:
                    continue

                name = parts[0]
                cmd = parts[1]
                args = parts[2].split(",")

                # Specialized environment variables for specific servers
                env = os.environ.copy()
                if name == "trading_mcp":
                    env.update(
                        {
                            "OPENAI_API_KEY": settings.OPENAI_API_KEY,
                            "REDDIT_CLIENT_ID": settings.REDDIT_CLIENT_ID,
                            "REDDIT_CLIENT_SECRET": settings.REDDIT_CLIENT_SECRET,
                            "REDDIT_USERNAME": settings.REDDIT_USERNAME,
                            "REDDIT_PASSWORD": settings.REDDIT_PASSWORD,
                        }
                    )

                bridge = MCPToolBridge(name, cmd, args, env=env)
                await bridge.initialize()
                self.bridges.append(bridge)
            except Exception as e:
                logger.error(f"Failed to load MCP server config '{cfg}': {e}")

        self._is_initialized = True

    def get_all_tools(self) -> List[StructuredTool]:
        """Returns a flattened list of all tools from all active bridges."""
        all_tools = []
        for b in self.bridges:
            all_tools.extend(b.tools)
        return all_tools


# Singleton
mcp_manager = MCPServerManager()
