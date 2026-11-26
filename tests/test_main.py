"""The command line (`python -m plugin_platform_mcp`): reads alone, its Main as JSON, its agents, servers and calls,
an agent's offer without a token; anything else its usage."""
from __future__ import annotations

import json

import pytest

from plugin_platform_mcp import __main__ as cli


@pytest.fixture
def alone(rig, monkeypatch):
    monkeypatch.setattr(cli, "MACHINE", rig.plugin)
    return rig


def test_status_and_the_lists(alone, capsys):
    token = alone.agent()
    assert cli.main(["status"]) == 0 and json.loads(capsys.readouterr().out)["valid"] is True
    assert cli.main([]) == 0
    capsys.readouterr()
    for what in ("clients", "servers", "calls"):
        assert cli.main([what]) == 0
        out = capsys.readouterr().out
        json.loads(out)
        assert token not in out


def test_an_offer_names_no_token(alone, capsys):
    assert cli.main(["offer", "hand"]) == 0
    offer = json.loads(capsys.readouterr().out)
    assert offer["variable"] == "LIMINAL_MCP_TOKEN" and "token" not in offer and offer["bridge"][1:3] == ["-I", "-S"]


def test_anything_else_is_its_usage(alone, capsys):
    assert cli.main(["grant", "hand"]) == 2 and "usage" not in capsys.readouterr().out
