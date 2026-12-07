"""The plugin conforms to the class contract (plugin API 2.2): liminal_libs.sources.conformance, read from the plugin
alone (nothing runs). A protocol plugin of the platform's AI plugins, drawn under AI plugins, Protocols, at 530; its
icon drawn by the library; its hooks the protocol base's and its own; every word of its contract among its hooks; the
route's hook and the hooks only another plugin asks never among what the platform asks; its versions and its floor as
pyproject says them."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import liminal_libs
import plugin_platform_mcp as module
from plugin_platform_mcp import upstream
from liminal_libs import internal
from liminal_libs.machines.protocol import ProtocolPlugin
from liminal_libs.sources.conformance import assert_module_conforms
from liminal_libs.ui import STATIC

HERE = Path(__file__).resolve().parent.parent
PYPROJECT = tomllib.loads((HERE / "pyproject.toml").read_text(encoding="utf-8"))
OWN = ("servers", "server_tools", "add_command", "add_address", "change_server", "remove_server", "set_secret",
       "forget_secret", "look_tools", "approve_tools", "start_server", "stop_server", "catalogue", "install_server",
       "uninstall_server", "calls_tab", "tools_tab", "catalogue_tab")


def test_it_conforms_to_the_class_contract():
    found = assert_module_conforms(module)
    assert [p.name for p in found] == ["mcp"] and all(p.api == "2.2" and not p.is_record for p in found)
    p = module.MACHINE
    assert isinstance(p, ProtocolPlugin) and p.title == "MCP" and len(p.about) <= 120
    assert p.interface()["apis"] == [a.name for a in p.apis]


def test_it_is_drawn_under_ai_plugins_protocols():
    p = module.MACHINE
    assert (p.SECTION, p.GROUP, p.order) == ("ai", "protocol", 530)


def test_its_icon_is_drawn_by_the_library():
    drawn = set(re.findall(r"^\s*([a-z]+):\s*'", (STATIC / "icons.js").read_text(encoding="utf-8"), re.M))
    assert module.MACHINE.ICON == "mcp" and "mcp" in drawn


def test_its_hooks_are_the_bases_and_its_own():
    p = module.MACHINE
    assert p.HOOKS == (*ProtocolPlugin.HOOKS, *OWN)
    for words in (p.READ_HOOKS, p.PAGE_ONLY_HOOKS, p.PLUGIN_ONLY_HOOKS, p.SERVICE_HOOKS, p.JOB_HOOKS):
        assert set(words) <= set(p.HOOKS)
    assert p.JOB_HOOKS == p.CANCEL_HOOKS == ("install_server",)
    changes = set(OWN) - set(p.READ_HOOKS)
    assert changes <= set(p.PAGE_ONLY_HOOKS), changes - set(p.PAGE_ONLY_HOOKS)
    assert [t.hook for t in p.TABS] == ["calls_tab", "tools_tab", "catalogue_tab"]


def test_the_internal_api_tab_finds_nothing_wrong():
    assert internal.problems(module.MACHINE) == []
    page = internal.internal_of(module.MACHINE)
    assert [s["class"] for s in page["standard"]][:2] == ["ProtocolPlugin", "AiPlugin"]
    assert [(a["plugin"], a["hook"]) for a in page["asks"]] == [("", "status")]


def test_its_versions_and_floor_are_pyprojects():
    project = PYPROJECT["project"]
    assert project["version"] == module.__version__ == module.MACHINE.version == "0.1.3"
    # what it tells an upstream server of itself names this release (O17, the T43 verify3's item 3: upstream.py's
    # CLIENT_INFO had no test, and put back to 0.1.1 nothing failed)
    assert upstream.CLIENT_INFO == {"name": "liminal-platform-mcp", "version": project["version"]}
    assert project["dependencies"] == [f"liminal-libs>={module.LIBS_FLOOR}"] and module.LIBS_FLOOR == "1.66.0"
    assert tuple(int(x) for x in liminal_libs.__version__.split(".")[:2]) >= (1, 66)
    assert project["entry-points"]["liminal.providers"] == {"mcp": "plugin_platform_mcp"}
    assert "mcp" not in project.get("dependencies", []) and project["optional-dependencies"]["dev"] == ["pytest>=8"]


def test_its_needs_rows_are_written_in_the_getattr_idiom():
    source = (HERE / "src" / "plugin_platform_mcp" / "__init__.py").read_text(encoding="utf-8")
    assert '*getattr(ProtocolPlugin, "NEEDS", ())' in source
    assert module.MACHINE.NEEDS[-1][:3] == ("internet", "yes", "part")
