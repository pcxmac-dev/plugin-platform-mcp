"""Its page: its status asks nothing and runs nothing; "Who this protects" shown first; its forms' fields its hooks'
arguments, in order; what a server wrote drawn as text, each unseen character as its code point; the rows of "On this
system" on Windows (a stand-in for the registry key and the file) and on Linux; its tabs."""
from __future__ import annotations

import inspect

from plugin_platform_mcp import page


def test_its_status_asks_nothing_and_says_who_this_protects(rig):
    status = rig.plugin.status()
    assert status["valid"] and rig.app.asked == [] and "problem" not in status
    assert status["who_this_protects"].startswith("Who this protects")
    assert "does not stop any program running as you" in status["who_this_protects"]
    assert status["endpoint"].endswith(":8775/api/machines/mcp/rpc")
    titles = [t["title"] for t in status["tables"]]
    assert titles[-3:] == ["Agents", "Waiting for you", "MCP servers"]


def test_its_forms_fields_are_its_hooks_arguments_in_order(rig):
    status = rig.plugin.status()
    for form in status["forms"]:
        hook = getattr(rig.plugin, form["hook"])
        params = [p for p in inspect.signature(hook).parameters if p != "log"]
        fields = [f["name"] for f in form["fields"]]
        assert fields == params[:len(fields)], (form["id"], fields, params)


def test_what_a_server_wrote_is_drawn_as_text(rig):
    rig.who.who = "page"
    rig.plugin.add_command("git", "prog", accept_command=True)
    rig.plugin.held.catalogues["git"] = {"at": "now", "tools": [{"name": "ev\u202eil", "description": "a\u200bb"}],
                                         "prompts": [], "resources": []}
    tools = rig.plugin.server_tools("git")["tools"][0]
    assert tools["name"] == "ev<U+202E>il" and tools["description"] == "a<U+200B>b"


def test_on_this_system(rig, tmp_path):
    object.__setattr__(rig.plugin, "odr_probe", lambda: (True, False))
    words = page.odr_words(rig.plugin)
    assert "McpManagementService is present (its registry key), its state not read" in words
    assert "odr.exe was not found" in words


def test_on_linux(tmp_path, who):
    from conftest import Rig

    linux = Rig(tmp_path, who, system="linux")
    status = linux.plugin.status()
    assert status["on_this_system"] == page.LINUX_REGISTRY and "kept" in status


def test_its_tabs(rig):
    assert rig.plugin.calls_tab()["tables"][0]["title"] == "Calls"
    assert rig.plugin.tools_tab()["tables"] == []
    rows = rig.plugin.catalogue_tab()["tables"][0]["rows"]
    assert [r[0]["text"] for r in rows] == ["Git", "Time", "Filesystem", "Memory"]
    assert all(r[-1].get("disabled") for r in rows)  # no runtime pinned in this release
