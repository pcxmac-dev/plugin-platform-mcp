"""MCP for Liminal: one MCP server for this machine's AI agents, on the platform's own port (the user, 2026-11-18:
"now i need an MCP plugin for platform, basically a protocol plugin that mediates MCP connections to resources by
local AI agents").

A protocol plugin of the platform's AI plugins (liminal-libs' ProtocolPlugin, plugin API 2.2), drawn under AI
plugins, Protocols. The base keeps its agents, their grants and their tokens (digests alone), holds the calls that
wait for the user's answer on its page and notes every call. This plugin speaks MCP toward the agents (serve.py, in
both eras: revisions.py), says what an agent can be granted (policy.py) of what stands behind it, and holds that:

- Liminal's own plugins, as their statuses: read only, granted per plugin, off by default (platform_status.py);
- local MCP servers over stdio, run as its own windowless children, and remote ones by address, asked twice
  (servers.py, holding.py, upstream.py);
- MCP's reference servers, pinned, installed only on a click (catalogue.py).

A stdio bridge (bridge.py) serves agents that only start stdio servers. What it does not stop is said on its page,
first: any program running as you, an agent's own shell among them, can reach the platform's API.

The user's answers of 2026-11-25 (their tenth): its first release is the plan's defaults: Liminal's plugins as
read-only statuses granted per plugin and off by default, a hand-wired agent's token shown once and valid 30 days, the
catalogue git, time, filesystem and memory, no web fetch; and (their eleventh) no test against the official SDK."""
from __future__ import annotations

import shutil
from collections import OrderedDict
from pathlib import Path
from typing import Mapping

from liminal_libs.apps.tabs import Tab
from liminal_libs.machines.ai import Refusal, exactly
from liminal_libs.machines.protocol import ProtocolPlugin, ProtocolRun

# set before its modules are imported: upstream.py reads it for what it tells a server of itself (CLIENT_INFO)
__version__ = "0.1.3"

from . import catalogue as pinned
from . import holding, page, platform_status, policy, serve as serving, servers as sv
from .apis import APIS

LIBS_FLOOR = "1.66.0"  # ProtocolPlugin (machines/protocol.py) and children.Piped


class McpRun(ProtocolRun):
    """Its run state: the base's, the agents' legacy sessions and the servers it holds."""

    def __init__(self):
        super().__init__()
        self.sessions: OrderedDict = OrderedDict()  # session id -> serve.Session, the least recently used first
        self.ended_sessions: list = []  # (agent, session) ended under the lock, their allowances ended after it
        self.holder = None  # holding.Holder, made with the plugin at its first use


class McpPlugin(ProtocolPlugin):
    """MCP's gateway for this machine's agents."""

    name = "mcp"
    title = "MCP"
    about = page.ABOUT
    order = 530
    version = __version__
    ICON = "mcp"
    LIBS_FLOOR = LIBS_FLOOR
    apis = APIS
    RUN_STATE = McpRun
    HOOKS = (*ProtocolPlugin.HOOKS, "servers", "server_tools", "add_command", "add_address", "change_server",
             "remove_server", "set_secret", "forget_secret", "look_tools", "approve_tools", "start_server",
             "stop_server", "catalogue", "install_server", "uninstall_server", "calls_tab", "tools_tab",
             "catalogue_tab")
    JOB_HOOKS = ("install_server",)
    CANCEL_HOOKS = ("install_server",)
    TABS = (Tab("calls", "Calls", "calls_tab", 2.0), Tab("tools", "Tools", "tools_tab", 10.0),
            Tab("catalogue", "Catalogue", "catalogue_tab", 60.0))
    READ_HOOKS = (*ProtocolPlugin.READ_HOOKS, "servers", "server_tools", "catalogue", "calls_tab", "tools_tab",
                  "catalogue_tab")
    PAGE_ONLY_HOOKS = (*ProtocolPlugin.PAGE_ONLY_HOOKS, "add_command", "add_address", "change_server",
                       "remove_server", "set_secret", "forget_secret", "look_tools", "approve_tools", "start_server",
                       "stop_server", "install_server", "uninstall_server")
    ASKS = (("", "status", "a plugin's status, for an agent you granted it"),)
    NEEDS = (*getattr(ProtocolPlugin, "NEEDS", ()),
             ("internet", "yes", "part", "a server held by its address on another machine, and the catalogue's "
                                         "downloads"))
    INTERNAL_NOTES = (
        *ProtocolPlugin.INTERNAL_NOTES,
        "Liminal's plugins reach agents only as their statuses, asked through the platform: no other hook of theirs "
        "is called through MCP, and never a protocol plugin's status.",
        "The servers it holds are its own children (children.Piped) or addresses checked at each connection; no "
        "agent's token is ever handed to one.",
    )

    # -- what is kept -------------------------------------------------------------------------------------------------
    @property
    def KEEPS(self) -> tuple:  # noqa: N802 - a declared word of the contract
        return (*ProtocolPlugin.KEEPS.fget(self),
                (self.variable("servers"), "the names of the MCP servers it holds"),
                ("LIMINAL_AI_MCP_SERVER_<S>", "one server's definition: its command or address, protocol, folder"),
                ("LIMINAL_AI_MCP_SERVER_<S>_APPROVED", "the digests of what you approved of it"),
                ("LIMINAL_AI_MCP_SERVER_<S>_SECRET_<N>", "a secret of one server's, handed to it alone"))

    @property
    def held(self) -> holding.Holder:
        if self._rt.holder is None:
            self._rt.holder = holding.Holder(self)
        return self._rt.holder

    def attach(self, app, login) -> dict:
        out = super().attach(app, login)
        self.held.load()
        return out

    def changed_outside(self) -> list[str]:
        return [*super().changed_outside(), *self.held.changed()]

    # -- the protocol -------------------------------------------------------------------------------------------------
    def serve(self, method, headers, body, client, gone):
        return serving.serve(self, method, headers, body, client, gone)

    def offer(self, client: str) -> dict:
        return page.offer(self, client)

    def origins(self) -> list:
        """What stands behind it, in a fixed order: Liminal's own plugins first, then each server by its name."""
        return [platform_status.PlatformOrigin(self.app, self.name),
                *(sv.ServerOrigin(self, n) for n in self.held.names())]

    def grantable(self) -> Mapping:
        return page.grantable(self)

    def grant(self, name, what, how=None, accept_both=False) -> dict:
        """The base's grant, held to more: a server's tools taken otherwise than its rule MAX_EXCEPTIONS at most; a
        server made for one agent (a memory server) granted to that agent alone; one agent granted both the git
        server and a filesystem folder holding its repository only once that is confirmed a second time."""
        self._from_page("grant")
        said = str(what if what is not None else "").strip()
        agent = str(name if name is not None else "").strip().lower()
        if said.startswith("tool:") and how not in (None, ""):
            server = said[5:].split("/", 1)[0]
            grants = self.grants_of(agent)
            if said not in grants and policy.exceptions(grants, server) >= policy.MAX_EXCEPTIONS:
                raise Refusal(f"{policy.MAX_EXCEPTIONS} tools of {server} at most are taken otherwise than its rule")
        server = policy.server_of(said)
        if server and how not in (None, "", "deny", "off"):
            only = self.held.defs.get(server, {}).get("agent")
            if only and only != agent:
                raise Refusal(f"{server} keeps {only}'s memory: it is granted to {only} alone")
            both = page.both_warning(self, agent, server)
            if both and not exactly(accept_both):
                raise Refusal(both, accept="accept_both")
        return super().grant(name, what, how)

    def guard_call(self, server: str, tool: str, arguments) -> str:
        return self.held.guard_call(server, tool, arguments)

    def running_for(self, server: str):
        return self.held.running_for(server)

    def catalogue_of(self, server: str) -> dict:
        return self.held.catalogue_of(server)

    def approved_of(self, server: str) -> dict:
        return self.held.approved_of(server)

    # -- its reads ----------------------------------------------------------------------------------------------------
    def servers(self) -> list[dict]:
        """The servers it holds, as the MCP servers table shows them. A read."""
        return self.held.rows()

    def server_tools(self, name) -> dict:
        """One server's catalogue as last looked at, each definition with whether it is approved. A read."""
        return page.server_tools(self, name)

    def catalogue(self) -> list[dict]:
        """The Catalogue's entries, each with its size, hosts, licence and whether it can be installed here. A read."""
        return page.catalogue_rows(self)

    def calls_tab(self) -> dict:
        """The Calls tab: the calls noted last, the newest first, their arguments masked and cut. A read."""
        return page.calls_tab(self)

    def tools_tab(self) -> dict:
        """The Tools tab: each server's definitions as last looked at, approved or not. A read."""
        return page.tools_tab(self)

    def catalogue_tab(self) -> dict:
        """The Catalogue tab: the pinned reference servers, each with its size, hosts and licence. A read."""
        return page.catalogue_tab(self)

    def main_more(self) -> dict:
        return page.main_more(self)

    # -- its page's changes -------------------------------------------------------------------------------------------
    def add_command(self, name, program, arguments="", folder="", protocol="legacy", accept_command=False) -> dict:
        """A local MCP server held as a command, asked twice: its second confirmation shows it whole."""
        self._from_page("add_command")
        return self.held.add_command(name, program, arguments, folder, protocol, accept_command)

    def add_address(self, name, address, protocol="legacy", accept_remote=False, accept_plain=False) -> dict:
        """A remote MCP server held by its address, asked twice (plain http once more); some addresses refused."""
        self._from_page("add_address")
        return self.held.add_address(name, address, protocol, accept_remote, accept_plain)

    def change_server(self, name, protocol="", folder=None) -> dict:
        """A held server's protocol or folder changed: it is stopped, and started again when needed."""
        self._from_page("change_server")
        return self.held.change(name, protocol, folder)

    def remove_server(self, name) -> dict:
        """A held server removed, with its secrets and what was approved of it."""
        self._from_page("remove_server")
        return self.held.remove(name)

    def set_secret(self, name, secret, value, header="") -> dict:
        """A secret of one server's kept through the login: its environment's, or a header's."""
        self._from_page("set_secret")
        return self.held.set_secret(name, secret, value, header)

    def forget_secret(self, name, secret) -> dict:
        """A secret of one server's forgotten."""
        self._from_page("forget_secret")
        return self.held.forget_secret(name, secret)

    def look_tools(self, name) -> dict:
        """A held server's tools, prompts and resources listed now (it is started for that): what waits for approval."""
        self._from_page("look_tools")
        return self.held.look(name)

    def approve_tools(self, name, accept=False) -> dict:
        """What a server listed last approved, each definition by its digest (a flagged one asked twice)."""
        self._from_page("approve_tools")
        return self.held.approve(name, accept)

    def start_server(self, name) -> dict:
        """A held server started now."""
        self._from_page("start_server")
        server = sv.name_of(name)
        self.held.running_for(server)
        return self._reply(f"{server} runs", True)

    def stop_server(self, name) -> dict:
        """A held server stopped now: its input closed, then ended with what it started."""
        self._from_page("stop_server")
        return self._reply(self.held.stop(sv.name_of(name)), True)

    def install_server(self, entry, name="", repository="", folders="", agent="", accept_licence=False,
                       log=None) -> dict:
        """One of the Catalogue's servers installed into its own folder and held as a stdio server, as a job: what it
        is said first (size, hosts, licence, what it reaches), its licence accepted next."""
        self._from_page("install_server")
        return page.install(self, entry, name, repository, folders, agent, accept_licence, log)

    def uninstall_server(self, name, accept_removal=False) -> dict:
        """An installed server of the Catalogue's removed: held no more, its folder gone (asked twice)."""
        self._from_page("uninstall_server")
        server = sv.name_of(name)
        d = self.held.definition(server)
        if not d.get("entry"):
            raise Refusal(f"{server} was not installed from the Catalogue: remove it instead")
        if not exactly(accept_removal):
            raise Refusal(f"Uninstall {server}? It is held no more and its folder is removed; what agents were "
                          "granted of it ends.", accept=pinned.ACCEPT_REMOVAL)
        self.held.remove(server)
        folder = Path(self.home) / "servers" / server
        shutil.rmtree(folder, ignore_errors=True)
        return self._reply(f"{server} uninstalled", True, [f"{folder} removed"])

    # -- stopping -----------------------------------------------------------------------------------------------------
    def app_stopping(self) -> None:
        serving.end_all(self)
        self.held.stop_all()


MACHINE = McpPlugin()

__all__ = ["MACHINE", "McpPlugin", "Refusal", "LIBS_FLOOR", "__version__"]
