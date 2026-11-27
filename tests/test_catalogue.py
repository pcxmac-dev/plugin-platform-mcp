"""The Catalogue: its four pinned entries; Install… refused in words while no uv and no Node.js 24 are pinned; with
stand-ins for them, its size, hosts and licence said first and the licence accepted next; uv's and npm's commands
word for word (--no-build; --ignore-scripts --no-audit --no-fund); the git server always started with --repository;
the filesystem server's folders confined, their .git read-only, and its calls with a .git segment refused; one agent
granted both over one repository warned twice; one memory file per agent, kept outside every server's
folder; Uninstall asked twice. Nothing is
downloaded, installed or started."""
from __future__ import annotations

from pathlib import Path

import pytest

from liminal_libs.machines import node
from liminal_libs.machines.ai import Refusal
from liminal_libs.machines.download import Source
from plugin_platform_mcp import catalogue as pinned, page as page_module, servers as sv


def page(rig, hook, *args, **kwargs):
    rig.who.who = "page"
    try:
        return getattr(rig.plugin, hook)(*args, **kwargs)
    finally:
        rig.who.who = None


def test_its_entries_are_pinned():
    assert [e.id for e in pinned.ENTRIES] == ["git", "time", "filesystem", "memory"]
    git = pinned.entry_of("git")
    assert (git.version, git.size, git.sha256[:8]) == ("2026.11.18", 38_999, "4a1b5ee4")
    assert pinned.wheel(git).name == "mcp_server_git-2026.11.18-py3-none-any.whl"
    fs = pinned.entry_of("filesystem")
    assert pinned.pin(fs).spec == "@modelcontextprotocol/server-filesystem@2.4.0"
    assert any("fetch" in left for left in pinned.LEFT_OUT)
    with pytest.raises(Refusal):
        pinned.entry_of("fetch")


def test_install_is_refused_while_no_runtime_is_pinned(rig, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(Refusal) as refused:
        page(rig, "install_server", "git", repository=str(repo))
    assert "pins no copy of uv" in str(refused.value)
    with pytest.raises(Refusal) as refused:
        page(rig, "install_server", "filesystem", folders=str(repo))
    assert "pins no Node.js 24" in str(refused.value)
    rows = {r["id"]: r for r in rig.plugin.catalogue()}
    assert rows["git"]["problem"] and rows["memory"]["problem"]


def test_the_licence_is_asked_after_its_size_hosts_and_licence_are_said(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(pinned, "UV", Source("https:" + "//example.test/uv.zip", "uv.zip", 1, "0" * 64))
    with pytest.raises(Refusal) as asked:
        page(rig, "install_server", "time")
    words = str(asked.value)
    assert asked.value.accept == "accept_licence"
    assert "14,047 bytes (the wheel), from pypi.org, files.pythonhosted.org" in words
    assert "Apache-2.0 for new or relicensed parts" in words and "unchecked by any sum pinned here" in words


def test_the_git_server_needs_its_repository(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(pinned, "UV", Source("https:" + "//example.test/uv.zip", "uv.zip", 1, "0" * 64))
    with pytest.raises(Refusal) as refused:
        page(rig, "install_server", "git", repository=str(tmp_path))
    assert "a whole path holding .git" in str(refused.value)
    argv, _ = pinned.command_of(pinned.entry_of("git"), tmp_path / "i", "windows", repository="C:/r")
    assert argv[-2:] == ["--repository", "C:/r"] and argv[0].endswith("mcp-server-git.exe")


def test_uvs_command_is_no_build(rig, tmp_path, monkeypatch):
    ran: list[list[str]] = []

    def stream(argv, line, *, env, cwd, timeout, cancel):
        ran.append([str(a) for a in argv])
        assert not any(k.upper().startswith("LIMINAL_") for k in env)
        return 0

    wheel = tmp_path / "w.whl"
    wheel.write_bytes(b"x")
    monkeypatch.setattr(type(rig.plugin), "fetch", lambda self, source, **k: wheel)
    lines = pinned.python_install(rig.plugin, pinned.entry_of("time"), tmp_path / "into", uv_program=tmp_path / "uv",
                                  log=lambda s: None, cancel=lambda: False, stream=stream)
    assert ran[0][1] == "venv" and ran[1][1:3] == ["pip", "install"]
    assert "--no-build" in ran[1] and ran[1][-1] == str(wheel) and "pinned sum" in lines[0]


def test_npms_command_never_runs_scripts(rig, tmp_path):
    ran: list[list[str]] = []

    def stream(argv, line, *, env, cwd, timeout, cancel):
        ran.append([str(a) for a in argv])
        return 1  # it fails: what was asked is what is looked at

    with pytest.raises(node.NpmError):
        pinned.node_install(rig.plugin, pinned.entry_of("memory"), tmp_path / "into", node_program=tmp_path / "node",
                            npm_cli=tmp_path / "npm-cli.js", log=lambda s: None, cancel=lambda: False, stream=stream)
    words = ran[0]
    assert words[2] == "install" and "@modelcontextprotocol/server-memory@2.2.1" == words[-1]
    for flag in ("--ignore-scripts", "--no-audit", "--no-fund"):
        assert flag in words


def test_the_filesystem_servers_folders_are_confined(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    plain = tmp_path / "plain"
    plain.mkdir()
    argv, _ = pinned.command_of(pinned.entry_of("filesystem"), tmp_path / "i", "linux", folders=[str(repo), str(plain)],
                                node_program="node")
    assert argv[2] == "--confine-roots"
    assert argv[3:5] == ["--read-only-dir", str(repo / ".git")] and argv[-2:] == [str(repo), str(plain)]


def held_filesystem(rig, folders):
    rig.plugin.held.defs["fs"] = {"how": "command", "argv": ["node", "x"], "protocol": "legacy", "secrets": {},
                                  "entry": "filesystem", "folders": list(folders)}
    rig.plugin.held.defs["git"] = {"how": "command", "argv": ["git-server"], "protocol": "legacy", "secrets": {},
                                   "entry": "git", "repository": folders[0]}


def test_a_git_path_of_the_filesystem_server_is_refused():
    d = {"entry": "filesystem"}
    assert pinned.guard(d, "write_file", {"path": "C:/repo/.git/config", "content": "x"})
    assert pinned.guard(d, "move_file", {"source": "a", "destination": "/r/.GIT/hooks/pre-commit"})
    assert pinned.guard(d, "read_file", {"paths": ["ok.txt", "r\\.git"]})
    assert not pinned.guard(d, "read_file", {"path": "C:/repo/.github/ok.yml"})
    assert not pinned.guard({"entry": "git"}, "x", {"path": ".git"})


def test_both_servers_over_one_repository_are_warned_twice(rig, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    held_filesystem(rig, [str(repo)])
    rig.agent()
    rig.who.who = "page"
    real = rig.plugin.grantable
    object.__setattr__(rig.plugin, "grantable", lambda: {**real(), "server:fs": ("allow", "ask", "ask twice", "deny"),
                                                         "server:git": ("allow", "ask", "ask twice", "deny")})
    rig.plugin.grant("hand", "server:fs", "allow")
    with pytest.raises(Refusal) as asked:
        rig.plugin.grant("hand", "server:git", "allow")
    assert asked.value.accept == "accept_both" and "git_add" in str(asked.value)
    assert rig.plugin.grant("hand", "server:git", "allow", accept_both=True)["ok"]


def test_one_memory_server_for_each_agent(rig, tmp_path, monkeypatch):
    rig.agent("one")
    rig.agent("two")
    entry = pinned.entry_of("memory")
    _, env = pinned.command_of(entry, tmp_path, "windows", memory_file=str(tmp_path / "one.jsonl"), node_program="n")
    assert env == {"MEMORY_FILE_PATH": str(tmp_path / "one.jsonl")}
    rig.plugin.held.hold_installed("memone", entry, ["n", "x"], env, "one", "", [])
    assert rig.plugin.held.defs["memone"]["agent"] == "one"
    rig.who.who = "page"
    object.__setattr__(rig.plugin, "grantable", lambda: {"server:memone": sv.policy.RULES})
    with pytest.raises(Refusal) as refused:
        rig.plugin.grant("two", "server:memone", "allow")
    assert "granted to one alone" in str(refused.value)
    assert rig.plugin.grant("one", "server:memone", "allow")["ok"]
    with pytest.raises(Refusal):
        page(rig, "install_server", "memory", agent="nobody")


def test_uninstall_is_asked_twice(rig, tmp_path):
    entry = pinned.entry_of("time")
    rig.plugin.held.hold_installed("time", entry, ["t"], {}, "", "", [])
    folder = Path(rig.plugin.home) / "servers" / "time"
    folder.mkdir(parents=True)
    with pytest.raises(Refusal) as asked:
        page(rig, "uninstall_server", "time")
    assert asked.value.accept == "accept_removal"
    page(rig, "uninstall_server", "time", accept_removal=True)
    assert not folder.exists() and rig.plugin.servers() == []


def test_a_tool_or_resources_grant_of_a_memory_server_is_its_agents_alone(rig, tmp_path):
    rig.agent("one")
    rig.agent("two")
    entry = pinned.entry_of("memory")
    _, env = pinned.command_of(entry, tmp_path, "windows", memory_file=str(tmp_path / "one.jsonl"), node_program="n")
    rig.plugin.held.hold_installed("memone", entry, ["n", "x"], env, "one", "", [])
    rig.who.who = "page"
    object.__setattr__(rig.plugin, "grantable", lambda: {"tool:memone/read_graph": sv.policy.RULES,
                                                         "resources:memone": sv.policy.SWITCH})
    for what, how in (("tool:memone/read_graph", "allow"), ("resources:memone", "on")):
        with pytest.raises(Refusal) as refused:
            rig.plugin.grant("two", what, how)
        assert "granted to one alone" in str(refused.value)
    assert rig.plugin.grant("two", "tool:memone/read_graph", "deny")["ok"]
    assert rig.plugin.grant("one", "tool:memone/read_graph", "allow")["ok"]


def test_a_tool_grant_of_the_filesystem_server_beside_git_is_warned_twice(rig, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    held_filesystem(rig, [str(repo)])
    rig.agent()
    rig.who.who = "page"
    real = rig.plugin.grantable
    object.__setattr__(rig.plugin, "grantable", lambda: {**real(), "server:git": sv.policy.RULES,
                                                         "tool:fs/write_file": sv.policy.RULES})
    rig.plugin.grant("hand", "server:git", "allow")
    with pytest.raises(Refusal) as asked:
        rig.plugin.grant("hand", "tool:fs/write_file", "allow")
    assert asked.value.accept == "accept_both"
    assert rig.plugin.grant("hand", "tool:fs/write_file", "allow", accept_both=True)["ok"]
    with pytest.raises(Refusal):  # and the other way round: git asked once fs is reached through one tool
        rig.plugin.grant("hand", "server:git", "ask")


def test_a_folder_named_otherwise_than_plainly_is_refused():
    d = {"entry": "filesystem"}
    assert pinned.guard(d, "write_file", {"path": "C:/work/proj/GIT~1/config", "content": "x"})
    assert pinned.guard(d, "write_file", {"path": "C:/work/proj/.git./config", "content": "x"})
    assert pinned.guard(d, "write_file", {"path": "C:/work/proj/.git /config", "content": "x"})
    assert pinned.guard(d, "write_file", {"path": "C:/work/proj/.git::$INDEX_ALLOCATION/config", "content": "x"})
    assert not pinned.guard(d, "write_file", {"path": "C:/work/proj/notes.txt", "content": "x"})
    assert not pinned.guard(d, "read_file", {"path": "../a/./b~/c.txt"})


def test_nested_repositories_are_made_read_only(tmp_path):
    work = tmp_path / "work"
    (work / "proj" / ".git").mkdir(parents=True)
    (work / "a" / "b" / "deep" / ".git").mkdir(parents=True)
    (work / "node_modules" / "x" / ".git").mkdir(parents=True)
    argv, _ = pinned.command_of(pinned.entry_of("filesystem"), tmp_path / "i", "linux", folders=[str(work)],
                                node_program="node")
    read_only = [argv[i + 1] for i, w in enumerate(argv) if w == "--read-only-dir"]
    assert sorted(read_only) == sorted([str(work / "proj" / ".git"), str(work / "a" / "b" / "deep" / ".git")])
    assert argv[-1] == str(work)


def test_a_repository_made_after_the_install_is_read_only_at_its_start(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    argv, _ = pinned.command_of(pinned.entry_of("filesystem"), tmp_path / "i", "linux", folders=[str(work)],
                                node_program="node")
    assert "--read-only-dir" not in argv
    (work / "late" / ".git").mkdir(parents=True)
    d = {"entry": "filesystem", "argv": argv, "folders": [str(work)]}
    started = pinned.read_only_argv(d, [str(work / "late")])
    assert started == [*argv[:3], "--read-only-dir", str(work / "late" / ".git"), str(work)]
    assert pinned.read_only_argv({"entry": "git", "argv": ["g", "--repository", "r"]}) == ["g", "--repository", "r"]


def test_uninstalling_a_server_named_memory_keeps_every_agents_memory(rig, monkeypatch):
    """The Catalogue names the memory server "memory": its Uninstall removes home/servers/memory, and an agent's
    graph (0.1.1) lies outside home/servers/, so it stays. Its runtime and its npm stood in for: nothing installed."""
    rig.agent("one")
    monkeypatch.setattr(pinned, "runtime_problem", lambda entry: "")
    monkeypatch.setattr(page_module, "runtime", lambda plugin, kind, say, cancel: ("node", "npm-cli.js"))
    monkeypatch.setattr(pinned, "node_install", lambda *args, **kwargs: [])
    assert page(rig, "install_server", "memory", name="memory", agent="one", accept_licence=True)["ok"]
    graph = Path(rig.plugin.held.defs["memory"]["env"]["MEMORY_FILE_PATH"])
    kept = '{"type":"entity","name":"one"}'
    graph.write_text(kept, encoding="utf-8")
    servers = Path(rig.plugin.home) / "servers"
    (servers / "memory" / "2.2.1").mkdir(parents=True, exist_ok=True)  # its install's folder
    assert servers not in graph.parents and graph == Path(rig.plugin.home) / "memory" / "one.jsonl"
    page(rig, "uninstall_server", "memory", accept_removal=True)
    assert not (servers / "memory").exists() and graph.read_text(encoding="utf-8") == kept
