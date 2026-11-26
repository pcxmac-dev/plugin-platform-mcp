"""Liminal's own plugins, as an agent may see them (a stand-in platform): their statuses as resources and read-only
tools, granted per plugin and off by default; never a protocol plugin's status, this one's included, nor a plugin that
is not a machine plugin's; no hook but status ever called; the Connections picture granted on its own."""
from __future__ import annotations

from plugin_platform_mcp.platform_status import CONNECTIONS_URI, PlatformOrigin, status_uri


def test_only_machine_plugins_that_are_not_protocols(rig):
    origin = PlatformOrigin(rig.app, "mcp")
    assert origin.plugins() == ["docker", "hw-stats"]
    assert [t["name"] for t in origin.tools()] == ["docker__status", "hw-stats__status", "connections"]
    assert all(t["annotations"]["readOnlyHint"] is True for t in origin.tools())
    assert [r["uri"] for r in origin.resources()] == [status_uri("docker"), status_uri("hw-stats"), CONNECTIONS_URI]


def test_granted_per_plugin_and_off_by_default(rig):
    token = rig.agent()
    sid = rig.initialize(token)
    tools = rig.post(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, mcp_session_id=sid)[1]
    assert tools["result"]["tools"] == []
    rig.who.who = "page"
    rig.plugin.grant("hand", "status:hw-stats", "on")
    rig.plugin.grant("hand", "connections", "on")
    rig.who.who = None
    tools = rig.post(token, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, mcp_session_id=sid)[1]
    assert [t["name"] for t in tools["result"]["tools"]] == ["platform__hw-stats__status", "platform__connections"]
    rig.post(token, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
        "name": "platform__connections", "arguments": {}}}, mcp_session_id=sid)
    rig.post(token, {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {
        "uri": status_uri("hw-stats")}}, mcp_session_id=sid)
    assert {hook for _, hook, _ in rig.app.asked} == {"status", "connections"}
    assert ("gate", "status", ()) not in rig.app.asked and ("mcp", "status", ()) not in rig.app.asked


def test_what_can_be_granted_names_no_protocol_plugin(rig):
    granted = rig.plugin.grantable()
    assert {"status:docker", "status:hw-stats", "connections"} <= set(granted)
    assert not any(w in granted for w in ("status:gate", "status:mcp", "status:massive"))
    assert granted["status:docker"]["hows"] == ("on", "off")
