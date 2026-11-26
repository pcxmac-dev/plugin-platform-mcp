"""The agents' side in MCP 2026-07-28: server/discover; each request's _meta naming its revision and the client's
capabilities; Mcp-Method and Mcp-Name checked against the body (-32020), Mcp-Name's Base64 form decoded first, a
missing header refused; an unknown method 404 with -32601, ping among them; an unsupported revision -32022 with the
ones spoken; resultType, ttlMs and cacheScope "private"; Mcp-Session-Id and Last-Event-ID not read; no x-mcp-header in
what it lists."""
from __future__ import annotations

import pytest

from plugin_platform_mcp import revisions as rv

from conftest import modern_body

V = "2026-07-28"


def post(rig, token, body, **headers):
    heard = {"mcp_protocol_version": V, "mcp_method": body.get("method", ""), **headers}
    return rig.post(token, body, **heard)


def test_discover_says_what_it_speaks(rig):
    token = rig.agent()
    status, data, headers = post(rig, token, modern_body("server/discover"))
    result = data["result"]
    assert status == 200 and "Mcp-Session-Id" not in headers
    assert result["supportedVersions"] == ["2026-07-28", "2025-11-25", "2025-06-18"]
    assert result["resultType"] == "complete" and result["ttlMs"] == 60000 and result["cacheScope"] == "private"
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "liminal-platform-mcp"
    assert set(result["capabilities"]) == {"tools", "resources", "prompts"}


def test_mcp_method_must_match_the_body(rig):
    token = rig.agent()
    status, data, _ = post(rig, token, modern_body("tools/list"), mcp_method="prompts/list")
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH
    status, data, _ = rig.post(token, modern_body("tools/list"), mcp_protocol_version=V)
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH  # missing
    status, data, _ = rig.post(token, modern_body("tools/list"), mcp_method="tools/list")
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH  # no MCP-Protocol-Version


def test_the_headers_revision_must_be_the_metas(rig):
    token = rig.agent()
    status, data, _ = post(rig, token, modern_body("tools/list"), mcp_protocol_version="2025-11-25")
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH


def test_a_request_without_its_meta_is_invalid_params(rig):
    token = rig.agent()
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    status, data, _ = post(rig, token, body)
    assert status == 400 and data["error"]["code"] == rv.INVALID_PARAMS


def test_an_unsupported_revision_names_the_ones_spoken(rig):
    token = rig.agent()
    status, data, _ = post(rig, token, modern_body("tools/list", version="2027-03-30"),
                           mcp_protocol_version="2027-03-30")
    assert status == 400 and data["error"]["code"] == rv.UNSUPPORTED_VERSION
    assert data["error"]["data"] == {"supported": ["2026-07-28", "2025-11-25", "2025-06-18"],
                                     "requested": "2027-03-30"}


@pytest.mark.parametrize("method", ["ping", "logging/setLevel", "completion/complete", "subscriptions/listen",
                                    "initialize-not"])
def test_an_unknown_method_is_404(rig, method):
    token = rig.agent()
    status, data, _ = post(rig, token, modern_body(method))
    assert status == 404 and data["error"]["code"] == rv.METHOD_NOT_FOUND


def test_mcp_name_is_checked_and_its_base64_form_decoded(rig):
    token = rig.agent(status__docker="on")
    body = modern_body("tools/call", params={"name": "platform__docker__status", "arguments": {}})
    assert post(rig, token, body)[0] == 400  # missing
    status, data, _ = post(rig, token, body, mcp_name="platform__other__status")
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH
    status, data, _ = post(rig, token, body, mcp_name=rv.header_of("platform__docker__status"))
    assert status == 200 and data["result"]["isError"] is False and data["result"]["resultType"] == "complete"
    assert "ttlMs" not in data["result"]  # a call's result is not cached
    encoded = "=?base64?" + "cGxhdGZvcm1fX2RvY2tlcl9fc3RhdHVz" + "?="  # the same name, as Base64
    assert post(rig, token, body, mcp_name=encoded)[0] == 200
    status, data, _ = post(rig, token, body, mcp_name="=?base64?!!!?=")
    assert status == 400 and data["error"]["code"] == rv.HEADER_MISMATCH


def test_the_base64_form_round_trips_and_plain_values_stay():
    for value in ("tools/call", "a name", " lead", "naïve", "=?base64?x?="):
        assert rv.header_value(rv.header_of(value)) == value
    assert rv.header_of("plain-name") == "plain-name"
    with pytest.raises(rv.HeaderError):
        rv.header_value("naïve")


def test_lists_carry_their_caching_hints_and_sessions_are_not_read(rig):
    token = rig.agent(status__docker="on")
    for method, key in (("tools/list", "tools"), ("resources/list", "resources"), ("prompts/list", "prompts"),
                        ("resources/templates/list", "resourceTemplates")):
        status, data, headers = post(rig, token, modern_body(method), mcp_session_id="whatever",
                                     last_event_id="7")
        result = data["result"]
        assert status == 200 and key in result and "Mcp-Session-Id" not in headers
        assert (result["resultType"], result["ttlMs"], result["cacheScope"]) == ("complete", 60000, "private")


def test_no_listed_definition_carries_x_mcp_header():
    tool = {"type": "object", "properties": {"region": {"type": "string", "x-mcp-header": "Region"},
                                             "nested": {"type": "object", "properties": {
                                                 "deep": {"type": "string", "x-mcp-header": "Deep"}}}}}
    stripped = rv.strip_headers(tool)
    assert "x-mcp-header" not in repr(stripped) and stripped["properties"]["region"] == {"type": "string"}


def test_a_notification_is_202(rig):
    token = rig.agent()
    body = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}
    assert post(rig, token, body) == (202, None, {})
