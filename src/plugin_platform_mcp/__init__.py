"""MCP for Liminal: one MCP server for this machine's AI agents, on the platform's own port (the user, 2026-11-18:
"now i need an MCP plugin for platform, basically a protocol plugin that mediates MCP connections to resources by
local AI agents").

A protocol plugin of the platform's AI plugins (liminal-libs' ProtocolPlugin, plugin API 2.2), drawn under AI
plugins, Protocols. The base keeps its agents, their grants and their tokens (digests alone), holds the calls that
wait for the user's answer on its page and notes every call; this plugin speaks MCP (serve.py) and says what an agent
can be granted (policy.py) of what stands behind it: Liminal's own plugins' statuses (platform_status.py)."""
from __future__ import annotations

from collections import OrderedDict
from typing import Mapping

from liminal_libs.machines.protocol import ProtocolPlugin, ProtocolRun

from . import platform_status, policy, revisions, serve as serving

__version__ = "0.1.0"


class McpRun(ProtocolRun):
    """Its run state: the base's, and the agents' legacy sessions."""

    def __init__(self):
        super().__init__()
        self.sessions: OrderedDict = OrderedDict()  # session id -> serve.Session, the least recently used first
        self.ended_sessions: list = []  # (agent, session) ended under the lock, their allowances ended after it


class McpPlugin(ProtocolPlugin):
    """MCP's gateway for this machine's agents."""

    name = "mcp"
    title = "MCP"
    about = ("One MCP server for this machine's AI agents: Liminal's plugins' states and MCP servers, each agent "
             "granted what you choose")
    order = 530
    version = __version__
    ICON = "mcp"
    LIBS_FLOOR = "1.66.0"  # ProtocolPlugin and children.Piped
    RUN_STATE = McpRun

    # -- the protocol -------------------------------------------------------------------------------------------------
    def serve(self, method, headers, body, client, gone):
        return serving.serve(self, method, headers, body, client, gone)

    def origins(self) -> list:
        """What stands behind it, in a fixed order: Liminal's own plugins first."""
        return [platform_status.PlatformOrigin(self.app, self.name)]

    def grantable(self) -> Mapping:
        out: dict = {}
        origin = platform_status.PlatformOrigin(self.app, self.name)
        for plugin in origin.plugins():
            out[policy.status_what(plugin)] = {
                "title": f"{plugin}'s status", "hows": policy.SWITCH,
                "note": "read only; a status can hold what you would not hand an agent (programs, rules, accounts)"}
        if origin.has_connections():
            out[policy.CONNECTIONS] = {"title": "The Connections picture", "hows": policy.SWITCH,
                                       "note": "read only: which program reached which, lately"}
        return out

    def app_stopping(self) -> None:
        serving.end_all(self)


MACHINE = McpPlugin()
__all__ = ["MACHINE", "McpPlugin", "__version__"]
