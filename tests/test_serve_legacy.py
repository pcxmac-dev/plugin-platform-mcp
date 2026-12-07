"""The agents' side in MCP's legacy era (2025-11-25 and 2025-06-18): initialize's answer, its session minted, kept for
its agent and ended after 30 idle minutes, another agent's session or an unknown one answered 404, a revision that
does not match the session's answered 400, notifications answered 202 with no body, GET 405 with Allow, DELETE ending
the session, ping, the lists as granted, and a call answered. Exchanges as the specification's examples write them."""
from __future__ import annotations

from plugin_platform_mcp import serve as serving


def test_initialize_answers_the_revision_asked_or_the_newest(rig):
    token = rig.agent()
    for asked, answered in (("2025-11-25", "2025-11-25"), ("2025-06-18", "2025-06-18"),
                            ("2025-03-26", "2025-11-25"), ("2024-11-05", "2025-11-25")):
        status, data, headers = rig.post(token, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": asked, "capabilities": {"roots": {}}, "clientInfo": {"name": "pi", "version": "1"}}})
        assert status == 200 and data["id"] == 1 and "Mcp-Session-Id" in headers
        result = data["result"]
        assert result["protocolVersion"] == answered
        assert result["capabilities"] == {"tools": {"listChanged": False}, "resources": {"listChanged": False},
                                          "prompts": {"listChanged": False}}
        assert result["serverInfo"]["name"] == "liminal-platform-mcp" and result["serverInfo"]["version"] == "0.1.3"
        assert "Liminal's page" in result["instructions"]
        assert "resultType" not in result


def test_a_session_is_the_agents_own_and_ends_idle(rig):
    one, two = rig.agent("one"), rig.agent("two")
    sid = rig.initialize(one)
    ping = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
    assert rig.post(one, ping, mcp_session_id=sid)[:2] == (200, {"jsonrpc": "2.0", "id": 2, "result": {}})
    status, data, _ = rig.post(two, ping, mcp_session_id=sid)
    assert status == 404 and data["error"]["code"] == -32600
    assert rig.post(one, ping, mcp_session_id="nope")[0] == 404
    assert rig.post(one, ping)[0] == 400  # no session named
    rig.clock.now += serving.IDLE_S - 1
    assert rig.post(one, ping, mcp_session_id=sid)[0] == 200  # used: idle again from now
    rig.clock.now += serving.IDLE_S
    assert rig.post(one, ping, mcp_session_id=sid)[0] == 404


def test_sessions_are_bounded_for_each_agent_the_oldest_ending(rig):
    token = rig.agent()
    sids = [rig.initialize(token) for _ in range(serving.MAX_EACH + 1)]
    ping = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
    assert rig.post(token, ping, mcp_session_id=sids[0])[0] == 404
    assert all(rig.post(token, ping, mcp_session_id=s)[0] == 200 for s in sids[1:])


def test_a_revision_other_than_the_sessions_is_refused(rig):
    token = rig.agent()
    sid = rig.initialize(token, "2025-06-18")
    ping = {"jsonrpc": "2.0", "id": 3, "method": "ping"}
    assert rig.post(token, ping, mcp_session_id=sid, mcp_protocol_version="2025-11-25")[0] == 400
    assert rig.post(token, ping, mcp_session_id=sid, mcp_protocol_version="2025-06-18")[0] == 200


def test_notifications_and_responses_are_answered_202_with_no_body(rig):
    token = rig.agent()
    sid = rig.initialize(token)
    assert rig.post(token, {"jsonrpc": "2.0", "method": "notifications/initialized"}, mcp_session_id=sid) == (
        202, None, {})
    assert rig.post(token, {"jsonrpc": "2.0", "id": 9, "result": {}}, mcp_session_id=sid) == (202, None, {})
    assert rig.post(token, {"jsonrpc": "2.0", "method": "notifications/cancelled",
                            "params": {"requestId": 4}}, mcp_session_id=sid) == (202, None, {})


def test_get_is_405_and_delete_ends_the_session(rig):
    token = rig.agent()
    status, _, headers = rig.plugin.rpc("GET", {"authorization": f"Bearer {token}"}, None, lambda: False)
    assert status == 405 and headers["Allow"] == "POST, DELETE"
    sid = rig.initialize(token)
    heard = {"authorization": f"Bearer {token}", "mcp-session-id": sid}
    assert rig.plugin.rpc("DELETE", heard, None, lambda: False)[0] == 204
    assert rig.plugin.rpc("DELETE", heard, None, lambda: False)[0] == 404
    assert rig.post(token, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, mcp_session_id=sid)[0] == 404


def test_a_batch_or_a_message_that_is_not_json_rpc_is_refused(rig):
    token = rig.agent()
    assert rig.post(token, [{"jsonrpc": "2.0", "id": 1, "method": "ping"}])[0] == 400
    assert rig.post(token, {"id": 1, "method": "ping"})[0] == 400
    assert rig.post(token, {"jsonrpc": "2.0", "id": True, "method": "ping"})[0] == 400


def test_no_token_is_401_with_its_challenge(rig):
    rig.agent()
    status, data, headers = rig.plugin.rpc("POST", {}, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, lambda: False)
    assert status == 401 and headers == {"WWW-Authenticate": "Bearer"} and "bearer token" in data["error"]


def test_the_lists_are_what_the_agent_is_granted(rig):
    bare = rig.agent("bare")
    granted = rig.agent("granted", status__docker="on")
    for token, tools in ((bare, []), (granted, ["platform__docker__status"])):
        sid = rig.initialize(token)
        status, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 5, "method": "tools/list"}, mcp_session_id=sid)
        assert status == 200 and [t["name"] for t in data["result"]["tools"]] == tools
        _, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 6, "method": "resources/list"}, mcp_session_id=sid)
        assert [r["uri"] for r in data["result"]["resources"]] == (
            ["liminal:" + "//platform/docker/status"] if tools else [])
        _, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 7, "method": "prompts/list"}, mcp_session_id=sid)
        assert data["result"] == {"prompts": []}
        _, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 8, "method": "resources/templates/list"},
                              mcp_session_id=sid)
        assert data["result"] == {"resourceTemplates": []}


def test_a_status_is_called_and_read_and_an_unknown_method_is_32601(rig):
    token = rig.agent(status__docker="on")
    sid = rig.initialize(token)
    status, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
        "name": "platform__docker__status", "arguments": {}}}, mcp_session_id=sid)
    result = data["result"]
    assert status == 200 and result["isError"] is False and '"engine": "29.1"' in result["content"][0]["text"]
    assert ("docker", "status", ()) in rig.app.asked
    _, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 10, "method": "resources/read", "params": {
        "uri": "liminal:" + "//platform/docker/status"}}, mcp_session_id=sid)
    assert data["result"]["contents"][0]["mimeType"] == "application/json"
    _, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {
        "name": "platform__hw-stats__status", "arguments": {}}}, mcp_session_id=sid)
    assert data["error"]["code"] == -32602  # not granted: a tool it does not have
    status, data, _ = rig.post(token, {"jsonrpc": "2.0", "id": 12, "method": "logging/setLevel",
                                       "params": {"level": "debug"}}, mcp_session_id=sid)
    assert status == 200 and data["error"]["code"] == -32601


def test_every_request_is_noted_and_drawn_as_the_agents(rig):
    token = rig.agent(status__docker="on")
    sid = rig.initialize(token)
    rig.post(token, {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
        "name": "platform__docker__status", "arguments": {}}}, mcp_session_id=sid)
    rows = rig.plugin.calls()
    assert rows[0]["method"] == "tools/call" and rows[0]["what"] == "platform__docker__status"
    assert rows[0]["decision"] == "allowed" and rows[0]["era"] == "2025-11-25"
    assert rows[1]["method"] == "initialize"
