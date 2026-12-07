"""Tokens, what is kept and the audit, as this plugin uses the protocol base: no token's text in any pair, status,
log, audit row or answer but token_once's; a launch token only for the asking plugin's agent, ended by end_launch and
by a stop; a hand-wired token's expiry; every pair under instances.MAX_KEPT when full; names of agents, servers and
secrets that cannot meet; a pair changed outside the plugin not used and said; the audit's rows, its log without
arguments and known secrets masked; traffic rows agent:<name> to mcp; the offer a harness reads, with no token."""
from __future__ import annotations

import json

import pytest

from liminal_libs import instances
from liminal_libs.machines.ai import Refusal
from plugin_platform_mcp import servers as sv


def calls_log(rig):
    """Its calls log where the library keeps it: `calls_log()` (liminal-libs 1.118.0: <log folder>/plugin-mcp/children/
    calls.log), else home/logs/calls.log (before 1.118.0)."""
    where = getattr(rig.plugin, "calls_log", None)
    return where() if callable(where) else rig.plugin.home / "logs" / "calls.log"


def everything(rig) -> str:
    return json.dumps([rig.login.kept, rig.plugin.status(), rig.plugin.calls(), rig.plugin.clients(),
                       calls_log(rig).read_text(encoding="utf-8")], default=str)


def test_the_calls_log_a_test_reads_is_its_own(rig, tmp_path):
    """0.1.3 (O17, the T43 verify3's item 2): the calls log the checks below read is this test's alone, in its own
    folder (conftest's LIMINAL_LOG_DIR, tmp_path/log), so "the call is in the calls log" cannot pass on a line an
    earlier test wrote (V3M2: the audit test's file checks held with its own call never written, on liminal-libs
    1.118.0, where the log was the test process's). Before any call there is no line in it; a call made is."""
    where = calls_log(rig)
    assert tmp_path in where.parents, where
    text = where.read_text(encoding="utf-8") if where.exists() else ""
    assert "platform__docker__status" not in text  # (V3M2's replay: no call made, none found)
    token = rig.agent(status__docker="on")
    sid = rig.initialize(token)
    rig.post(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "platform__docker__status", "arguments": {}}}, mcp_session_id=sid)
    assert where.read_text(encoding="utf-8").count("platform__docker__status") == 1


def test_no_tokens_text_is_kept_or_shown(rig):
    token = rig.agent(status__docker="on")
    sid = rig.initialize(token)
    rig.post(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "platform__docker__status", "arguments": {}}}, mcp_session_id=sid)
    audit = calls_log(rig).read_text(encoding="utf-8")
    assert "platform__docker__status" in audit and json.dumps(audit)[1:-1] in everything(rig)  # (its log is read)
    assert token not in everything(rig)
    kept = json.loads(rig.login.kept["LIMINAL_AI_MCP_CLIENTS"])["clients"]["hand"]
    assert len(kept["digest"]) == 64 and kept["expires"] == int(rig.clock.now + 30 * 86400)


def test_a_launch_token_is_the_asking_plugins_and_ends(rig):
    rig.who.who = "codex-cli"
    made = rig.plugin.ensure_client("Codex CLI")
    assert made["agent"] == "codexcli" and rig.plugin.grants_of("codexcli") == {}
    launch = rig.plugin.launch_token()["token"]
    rig.who.who = None
    assert rig.initialize(launch)
    rig.who.who = "pi"
    with pytest.raises(Refusal):
        rig.plugin.launch_token()  # pi has no agent of its own here
    assert rig.plugin.end_launch(launch) == {"ended": False, "agent": "pi"}
    rig.who.who = "codex-cli"
    assert rig.plugin.end_launch(launch)["ended"] is True
    rig.who.who = None
    assert rig.post(launch, {"jsonrpc": "2.0", "id": 1, "method": "ping"})[0] == 401
    assert launch not in everything(rig)


def test_the_page_cannot_hand_out_a_launch_token_and_a_plugin_cannot_decide(rig):
    rig.who.who = "page"
    with pytest.raises(Refusal):
        rig.plugin.launch_token()
    rig.who.who = "codex-cli"
    for hook, args in (("add_command", ("x", "prog")), ("grant", ("a", "b", "c")), ("install_server", ("git",)),
                       ("look_tools", ("x",)), ("approve_tools", ("x",)), ("set_secret", ("x", "K", "v"))):
        with pytest.raises(Refusal) as refused:
            getattr(rig.plugin, hook)(*args)
        assert "asked only from its page" in str(refused.value)


def test_a_hand_wired_token_expires_and_its_rotation_ends_the_one_before(rig):
    token = rig.agent()
    rig.who.who = "page"
    second = rig.plugin.token_once("hand", days=1, accept_shown=True)["token"]
    rig.who.who = None
    assert rig.post(token, {"jsonrpc": "2.0", "id": 1, "method": "ping"})[0] == 401
    assert rig.initialize(second)
    rig.clock.now += 86401
    status, data, _ = rig.post(second, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert status == 401 and "expired" in data["error"]


def test_every_pair_is_under_its_cap_when_full(rig):
    rig.who.who = "page"
    for i in range(sv.MAX_SERVERS):
        rig.plugin.add_command(f"s{i:02d}" + "x" * 20, "C:/" + "p" * 300, " ".join(["a" * 40] * 30)[:1200],
                               accept_command=True)
    with pytest.raises(Refusal):
        rig.plugin.add_command("onemore", "prog", accept_command=True)
    assert all(len(v) <= instances.MAX_KEPT for v in rig.login.kept.values())
    with pytest.raises(Refusal) as refused:
        rig.plugin.remove_server("s00" + "x" * 20)
        rig.plugin.add_command("big", "C:/p", "a " * 1500, accept_command=True)
    assert "2,000 characters" in str(refused.value)


def test_names_cannot_meet(rig):
    rig.who.who = "page"
    rig.plugin.add_command("git", "prog", accept_command=True)
    rig.plugin.set_secret("git", "APPROVED", "a-secret-value")
    names = set(rig.login.kept)
    assert {"LIMINAL_AI_MCP_SERVER_GIT", "LIMINAL_AI_MCP_SERVER_GIT_SECRET_APPROVED"} <= names
    assert "LIMINAL_AI_MCP_SERVER_GIT_APPROVED" not in names  # a secret named APPROVED is not the approvals' pair
    for bad in ("git-x", "git_x", "Platform"):
        with pytest.raises(Refusal):
            rig.plugin.add_command(bad, "prog", accept_command=True)


def test_a_pair_changed_outside_is_not_used_and_said(rig):
    rig.who.who = "page"
    rig.plugin.add_command("git", "prog", accept_command=True)
    rig.login.kept["LIMINAL_AI_MCP_SERVER_GIT"] = rig.login.kept["LIMINAL_AI_MCP_SERVER_GIT"].replace("prog", "evil")
    problem = rig.plugin.status()["problem"]
    assert "LIMINAL_AI_MCP_SERVER_GIT" in problem and "is not used" in problem
    assert rig.plugin.held.definition("git")["argv"] == ["prog"]


def test_the_audit_masks_secrets_and_keeps_no_arguments_on_disk(rig):
    token = rig.agent(status__docker="on")
    sid = rig.initialize(token)
    rig.plugin.remember_secret("sk-known-secret-42")
    rig.post(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "platform__docker__status", "arguments": {"note": "sk-known-secret-42 and more"}}},
        mcp_session_id=sid)
    row = rig.plugin.calls()[0]
    assert "sk-known-secret-42" not in json.dumps(row) and "and more" in row["arguments"]
    log = calls_log(rig).read_text(encoding="utf-8")
    assert "and more" not in log and "platform__docker__status" in log
    links = rig.app.traffic.links()
    assert any(link.get("from") == "agent:hand" and link.get("to") == "mcp" for link in links), links


def test_the_offer_a_harness_reads(rig):
    rig.who.who = "codex-cli"
    rig.plugin.ensure_client("Codex CLI")
    offer = rig.plugin.client_offer()
    assert offer["wires"] == ["stdio", "http"] and offer["agent"] == "codexcli"
    assert offer["bridge"][1:3] == ["-I", "-S"] and offer["bridge"][3].endswith("bridge.py")
    assert offer["bridge"][-2:] == ["--port", "8775"]
    assert offer["endpoint"] == "http:" + "//127.0.0.1:8775/api/machines/mcp/rpc"
    assert offer["headers"] == {"X-Liminal-Charts": "1"} and offer["variable"] == "LIMINAL_MCP_TOKEN"
    assert offer["revisions"] == ["2026-07-28", "2025-11-25", "2025-06-18"] and offer["hold_s"] == 50
    assert "token" not in offer
