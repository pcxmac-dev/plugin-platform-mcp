"""A server held by its address, through a stand-in transport and resolver: JSON answers and event streams; its
session kept and a 404 opening a new one; its headers from its secrets, never an agent's Authorization; asked twice,
plain http once more; refused: Liminal's ports, WSL's relay, loopback, link-local, metadata and this machine's own
addresses; its name resolved at each connection, every answer checked, the connection pinned; no redirect followed; a
401 with resource metadata said and never fetched; a tool's bad x-mcp-header left out and good ones mirrored."""
from __future__ import annotations

import json

import pytest

from liminal_libs.machines.ai import Refusal
from plugin_platform_mcp import revisions as rv, servers as sv, upstream

HTTPS = "https:" + "//"
URL = HTTPS + "mcp.example.test/mcp"


class Transport:
    """The network as a test has it: each request noted, each answered by `reply(method, headers, message)`."""

    def __init__(self):
        self.sent: list[tuple[str, str, dict, dict | None, str]] = []
        self.session = "s-1"
        self.stream = False
        self.status_for: dict[str, tuple[int, dict, bytes]] = {}
        self.tools = [{"name": "search", "inputSchema": {"type": "object", "properties": {
            "region": {"type": "string", "x-mcp-header": "Region"}}}},
            {"name": "bad", "inputSchema": {"type": "object", "properties": {
                "n": {"type": "number", "x-mcp-header": "N"}}}}]

    def __call__(self, method, url, headers, body, address, timeout):
        message = json.loads(body) if body else None
        self.sent.append((method, url, dict(headers), message, address))
        name = (message or {}).get("method", "")
        if name in self.status_for:
            return self.status_for.pop(name)
        if method == "DELETE":
            return 200, {}, b""
        if message is None or "id" not in message:
            return 202, {}, b""
        rid = message["id"]
        if headers.get("Mcp-Session-Id") not in (None, self.session):
            return 404, {}, b"{}"
        if name == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "x"}}
            data = json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}).encode()
            return 200, {"content-type": "application/json", "mcp-session-id": self.session}, data
        if name == "server/discover":
            result = {"resultType": "complete", "supportedVersions": ["2026-07-28"], "capabilities": {}}
        elif name == "tools/list":
            result = {"tools": self.tools}
        elif name == "tools/call":
            result = {"content": [{"type": "text", "text": "found"}]}
        else:
            return 200, {"content-type": "application/json"}, json.dumps(
                {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "no"}}).encode()
        answer = {"jsonrpc": "2.0", "id": rid, "result": result}
        if self.stream:
            text = (f"event: message\ndata: {json.dumps({'jsonrpc': '2.0', 'method': 'notifications/progress'})}\n\n"
                    f"data: {json.dumps(answer)}\n\n")
            return 200, {"content-type": "text/event-stream"}, text.encode()
        return 200, {"content-type": "application/json"}, json.dumps(answer).encode()


class Resolver:
    def __init__(self, answers=None):
        self.answers = answers or {"mcp.example.test": ["203.0.113.7"]}
        self.asked: list[str] = []

    def __call__(self, host, port):
        self.asked.append(host)
        return list(self.answers.get(host, []))


@pytest.fixture
def web(rig):
    t, r = Transport(), Resolver()
    rig.plugin.held.transport, rig.plugin.held.resolver = t, r
    rig.plugin.held.auto_reap = False
    rig.transport, rig.resolver = t, r
    return rig


def page(rig, hook, *args, **kwargs):
    rig.who.who = "page"
    try:
        return getattr(rig.plugin, hook)(*args, **kwargs)
    finally:
        rig.who.who = None


def add(rig, name="remote", url=URL, protocol="legacy", **more):
    return page(rig, "add_address", name, url, protocol, accept_remote=True, **more)


def test_an_address_is_asked_twice_and_plain_http_once_more(web):
    with pytest.raises(Refusal) as asked:
        page(web, "add_address", "remote", URL)
    assert asked.value.accept == "accept_remote" and "another machine" in str(asked.value)
    plain = "http:" + "//192.168.1.50:8080/mcp"
    with pytest.raises(Refusal) as asked:
        page(web, "add_address", "lan", plain, accept_remote=True)
    assert asked.value.accept == "accept_plain"
    with pytest.raises(Refusal) as asked:
        page(web, "add_address", "lan", plain, accept_plain=True)
    assert "a machine of your network" in str(asked.value)
    assert add(web, "lan", plain, accept_plain=True)["ok"]
    assert web.plugin.held.defs["lan"]["lan"] is True


@pytest.mark.parametrize("url, why", [
    (HTTPS + "10.0.0.5:8775/mcp", "Liminal's own apps' ports"),
    (HTTPS + "10.0.0.5:9795/mcp", "Liminal's own apps' ports"),
    (HTTPS + "10.0.0.5:9000/mcp", "WSL's relay"),
    (HTTPS + "127.0.0.1:3000/mcp", "loopback"),
    (HTTPS + "localhost:3000/mcp", "this machine"),
    (HTTPS + "[::1]:3000/mcp", "loopback"),
    (HTTPS + "169.254.169.254/latest", "metadata"),
    (HTTPS + "169.254.10.1/x", "link-local"),
    (HTTPS + "[fe80::1]/x", "link-local"),
    (HTTPS + "0.0.0.0/x", "names no machine"),
    (HTTPS + "192.168.1.20:5001/mcp", "an address of this machine's"),
    (HTTPS + "user:pw@mcp.example.test/mcp", "no name or password"),
    ("ftp:" + "//mcp.example.test/", "https://"),
])
def test_addresses_that_are_refused(web, url, why):
    with pytest.raises(Refusal) as refused:
        add(web, "x", url)
    assert why in str(refused.value)


def test_reserved_and_badly_named_servers_are_refused(web):
    for name in ("platform", "mcp", "liminal", "page", "my-server", "a" * 25, ""):
        with pytest.raises(Refusal):
            add(web, name)


def test_the_name_is_resolved_at_each_connection_and_every_answer_checked(web):
    add(web)
    web.resolver.answers["mcp.example.test"] = ["203.0.113.7", "127.0.0.1"]
    with pytest.raises(upstream.UpstreamError) as refused:
        page(web, "look_tools", "remote")
    assert "resolves to 127.0.0.1" in str(refused.value) and web.transport.sent == []
    web.resolver.answers["mcp.example.test"] = ["169.254.169.254"]
    with pytest.raises(upstream.UpstreamError):
        page(web, "look_tools", "remote")
    web.resolver.answers["mcp.example.test"] = ["203.0.113.9"]
    page(web, "look_tools", "remote")
    assert {s[4] for s in web.transport.sent} == {"203.0.113.9"}  # pinned to the checked address
    assert all(s[1] == URL for s in web.transport.sent)  # its Host and TLS name kept as the address's


def test_json_and_streamed_answers_and_the_session_kept(web):
    add(web)
    page(web, "look_tools", "remote")
    sent = web.transport.sent
    assert sent[0][3]["method"] == "initialize" and "Mcp-Session-Id" not in sent[0][2]
    assert all(s[2].get("Mcp-Session-Id") == "s-1" for s in sent[1:])
    assert all(s[2].get("MCP-Protocol-Version") == "2025-06-18" for s in sent[1:])
    web.transport.stream = True
    page(web, "stop_server", "remote")
    said = page(web, "look_tools", "remote")
    assert said["said"].startswith("remote lists 2 tools")


def test_a_404_opens_a_new_session_once(web):
    add(web)
    page(web, "look_tools", "remote")
    web.transport.session = "s-2"
    page(web, "approve_tools", "remote")
    token = web.agent(**{"server__remote": "allow"})
    sid = web.initialize(token)
    answer = web.post(token, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                              "params": {"name": "remote__search", "arguments": {"region": "eu"}}},
                      mcp_session_id=sid)
    assert answer[1]["result"]["content"][0]["text"] == "found"
    initializes = [s for s in web.transport.sent if s[3] and s[3].get("method") == "initialize"]
    assert len(initializes) == 2


def test_headers_come_from_its_secrets_never_from_the_agent(web):
    add(web)
    page(web, "set_secret", "remote", "KEY", "Bearer upstream-key-0123", header="Authorization")
    page(web, "look_tools", "remote")
    page(web, "approve_tools", "remote")
    token = web.agent(**{"server__remote": "allow"})
    sid = web.initialize(token)
    web.post(token, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                     "params": {"name": "remote__search", "arguments": {}}}, mcp_session_id=sid)
    for _, _, headers, _, _ in web.transport.sent:
        assert headers.get("Authorization") == "Bearer upstream-key-0123"
        assert token not in json.dumps(headers)
    with pytest.raises(Refusal):
        page(web, "set_secret", "remote", "bad-name", "x")


def test_no_redirect_is_followed_and_a_401_names_its_metadata_unfetched(web):
    add(web)
    web.transport.status_for["initialize"] = (302, {"location": HTTPS + "evil.example.test/"}, b"")
    with pytest.raises(upstream.UpstreamError) as failed:
        page(web, "look_tools", "remote")
    assert "redirect: it is not followed" in str(failed.value)
    meta = HTTPS + "mcp.example.test/.well-known/oauth-protected-resource"
    web.transport.status_for["initialize"] = (401, {"www-authenticate": f'Bearer resource_metadata="{meta}"'}, b"")
    with pytest.raises(upstream.UpstreamError) as failed:
        page(web, "look_tools", "remote")
    assert meta in str(failed.value) and "not fetched" in str(failed.value)
    assert all(meta not in s[1] for s in web.transport.sent)


def test_bad_header_tools_are_left_out_and_good_ones_mirrored(web):
    add(web, protocol="2026-07-28")
    said = page(web, "look_tools", "remote")
    assert any("bad: left out" in line for line in said["lines"])
    page(web, "approve_tools", "remote")
    token = web.agent(**{"server__remote": "allow"})
    sid = web.initialize(token)
    listed = web.post(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, mcp_session_id=sid)
    tools = listed[1]["result"]["tools"]
    assert [t["name"] for t in tools] == ["remote__search"] and "x-mcp-header" not in json.dumps(tools)
    web.post(token, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                     "params": {"name": "remote__search", "arguments": {"region": "eu west"}}}, mcp_session_id=sid)
    called = [s for s in web.transport.sent if s[3] and s[3].get("method") == "tools/call"][-1][2]
    assert called["Mcp-Method"] == "tools/call" and called["Mcp-Name"] == "search"
    assert rv.header_value(called["Mcp-Param-Region"]) == "eu west"
    assert called["MCP-Protocol-Version"] == "2026-07-28"


def test_header_marks_follow_the_specifications_rules():
    good = {"inputSchema": {"type": "object", "properties": {"a": {"type": "integer", "x-mcp-header": "A"}}}}
    assert upstream.header_params(good) == ({"A": ["a"]}, "")
    nested = {"inputSchema": {"type": "object", "properties": {"a": {"anyOf": [
        {"type": "string", "x-mcp-header": "A"}]}}}}
    assert upstream.header_params(nested)[1]
    twice = {"inputSchema": {"type": "object", "properties": {"a": {"type": "string", "x-mcp-header": "A"},
                                                              "b": {"type": "string", "x-mcp-header": "a"}}}}
    assert upstream.header_params(twice)[1]
    assert upstream.param_headers(good, {"a": 7}) == {"Mcp-Param-A": "7"}


def test_ip_rules():
    assert sv.ip_problem("203.0.113.1") == ""
    assert "metadata" in sv.ip_problem("fd00:ec2::254")
    assert "loopback" in sv.ip_problem("::ffff:127.0.0.1")
    assert sv.is_lan("10.1.2.3") and not sv.is_lan("203.0.113.1")
