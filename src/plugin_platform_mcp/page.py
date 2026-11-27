"""Its page: the words, tables and forms (each form's fields are its hook's arguments, in order), the offer a harness
reads, what can be granted, and the Catalogue's install. Every string a server or an agent wrote is drawn as text,
each character that draws nothing or turns the text's direction shown as its code point.

Its status asks nothing over the network and starts nothing: what it shows of the servers is what was looked at last,
and what it says of Windows' own MCP registry is read from a registry key and a file."""
from __future__ import annotations

import os
from pathlib import Path

from liminal_libs import console, stop
from liminal_libs.machines.ai import Refusal
from liminal_libs.machines.protocol import visible

from . import catalogue as pinned
from . import policy, revisions as rv, servers as sv, upstream

ABOUT = "One MCP server for this machine's AI agents: Liminal's plugins' states and MCP servers, granted as you choose"
BRIDGE = Path(__file__).resolve().parent / "bridge.py"
ROUTE = "/api/machines/mcp/rpc"
LOOPBACK = "http:" + "//127.0.0.1"  # (put together here: no address is written whole in the code)
WRITE_HEADER = ("X-Liminal-Charts", "1")
WHO_THIS_PROTECTS = (
    "Who this protects: what an agent gets through its MCP connection is what you grant it here, and its risky calls "
    "wait for your answer on this page. It does not stop any program running as you: the platform answers every such "
    "program, and through its API a program can do whatever this page can, answer what waits here and change what is "
    "granted included. On Windows every pair of Liminal's is in your user environment, readable by every program you "
    "run. So an agent whose own commands run as you, without a sandbox that keeps them off this machine's loopback "
    "(Pi, Aider, OpenCode and goose for the commands you allow, Codex with its commands' network on), can do through "
    "the platform's API whatever its grants here say it may not. For such an agent the gateway records and advises; "
    "it contains nothing. Until a proof of your presence that a program cannot script exists, a signed-in session is "
    "all the platform asks before a decision here: a speed bump.")
ODR_WINDOWS = ("Windows' own MCP registry (the On-device Agent Registry) is a preview. McpManagementService is "
               "{service}; odr.exe was {odr}: nothing is registered there from here.")
LINUX_REGISTRY = "No system MCP registry exists on Linux: this plugin is the only one."


def port_of(plugin) -> int:
    env = plugin.out.env if plugin.out.env is not None else os.environ
    return stop.app_port("platform", env)


def bridge_command(plugin) -> list[str]:
    """The bridge, run by its own path under the platform's Python with a console (-I -S: nothing of the folder it
    runs in, and no site, is imported)."""
    return [console.with_console(), "-I", "-S", str(BRIDGE), "--port", str(port_of(plugin))]


def endpoint(plugin) -> str:
    return f"{LOOPBACK}:{port_of(plugin)}{ROUTE}"


def offer(plugin, client: str) -> dict:  # noqa: ARG001 - the same ways for every agent
    """How an agent is wired to it, as a harness reads it: both ways, the bridge's command, the route's address and its
    header, the revisions spoken. Never a token."""
    return {"wires": ["stdio", "http"], "bridge": bridge_command(plugin), "endpoint": endpoint(plugin),
            "headers": {WRITE_HEADER[0]: WRITE_HEADER[1]}, "revisions": list(rv.ALL)}


def grantable(plugin) -> dict:
    """What a grant can name now: each plugin's status and the Connections picture (on or off), each server held (its
    rule), its resources and prompts (on or off), and each approved tool of it (a rule of its own, the one its
    annotations suggest said)."""
    from .platform_status import PlatformOrigin

    out: dict = {}
    origin = PlatformOrigin(plugin.app, plugin.name)
    for name in origin.plugins():
        out[policy.status_what(name)] = {
            "title": f"{name}'s status", "hows": policy.SWITCH,
            "note": "read only; a status can hold what you would not hand an agent (programs, rules, accounts)"}
    if origin.has_connections():
        out[policy.CONNECTIONS] = {"title": "The Connections picture", "hows": policy.SWITCH,
                                   "note": "read only: which program reached which, lately"}
    for server in plugin.held.names():
        out[policy.server_what(server)] = {"title": f"{server}'s tools", "hows": policy.RULES,
                                           "note": "every approved tool of it, unless a tool is taken otherwise"}
        out[policy.resources_what(server)] = {"title": f"{server}'s resources and prompts", "hows": policy.SWITCH,
                                              "note": "read through it when an agent asks"}
        for tool in sv.ServerOrigin(plugin, server).tools():
            out[policy.tool_what(server, tool["name"])] = {
                "title": f"{server}'s {visible(tool['name'])}", "hows": policy.RULES,
                "note": f"its annotations suggest {policy.suggested(tool.get('annotations'))}: the rule is yours"}
    return out


def both_warning(plugin, agent: str, server: str) -> str:
    """"" or the warning given before one agent is granted both the git server and a filesystem server whose folders
    hold that repository (a .git/config written through one runs through the other's git_add)."""
    held = plugin.held.defs
    d = held.get(server) or {}
    grants = plugin.grants_of(agent)
    granted = [s for s in held if s != server and policy.holds(grants, s)]
    pairs = []
    for other in granted:
        o = held[other]
        if d.get("entry") == "git" and o.get("entry") == "filesystem":
            pairs.append((d.get("repository", ""), o.get("folders") or [], other))
        if d.get("entry") == "filesystem" and o.get("entry") == "git":
            pairs.append((o.get("repository", ""), d.get("folders") or [], other))
    for repo, folders, other in pairs:
        if repo and pinned.overlaps(repo, folders):
            return (f"{agent} would hold both {server} and {other} over {repo}: a .git/config written through the "
                    "filesystem server runs through the git server's git_add. The gateway refuses .git paths of the "
                    "filesystem server, and still: grant both?")
    return ""


def server_tools(plugin, name) -> dict:
    server = sv.name_of(name)
    cat, ok = plugin.held.catalogue_of(server), plugin.held.approved_of(server)
    out = {"server": server, "looked": cat.get("at") or "never", "left": list(cat.get("left") or [])}
    for kind in ("tools", "prompts", "resources"):
        rows = []
        for item in cat.get(kind) or []:
            key, value = upstream.digest_of(item, kind)
            row = {"name": visible(str(item.get("uri" if kind == "resources" else "name") or "")),
                   "description": visible(str(item.get("description") or ""))[:600],
                   "approved": (ok.get(kind) or {}).get(key) == value,
                   "changed": key in (ok.get(kind) or {}) and (ok.get(kind) or {}).get(key) != value}
            if kind == "tools":
                row["suggested"] = policy.suggested(item.get("annotations"))
                row["left_out"] = upstream.header_params(item)[1]
            rows.append(row)
        out[kind] = rows
    return out


def catalogue_rows(plugin) -> list[dict]:
    out = []
    for e in pinned.ENTRIES:
        out.append({"id": e.id, "title": e.title, "package": f"{e.package} {e.version}", "kind": e.kind,
                    "size": e.size, "hosts": list(e.hosts), "licence": e.licence, "reaches": e.reaches,
                    "advisories": list(e.advisories), "problem": pinned.runtime_problem(e),
                    "held": [n for n, d in plugin.held.defs.items() if d.get("entry") == e.id]})
    return out


# -- what the page draws ----------------------------------------------------------------------------------------------
def odr_words(plugin) -> str:
    if plugin.system != "windows":
        return LINUX_REGISTRY
    service, odr = odr_state(plugin)
    return ODR_WINDOWS.format(service="present (its registry key), its state not read" if service else "not present",
                              odr="found" if odr else "not found")


def odr_state(plugin) -> tuple[bool, bool]:
    """Whether McpManagementService's key and odr.exe are there: a key and a file looked at, no process."""
    probe = getattr(plugin, "odr_probe", None)
    if callable(probe):
        return probe()
    service = False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\McpManagementService"):
            service = True
    except (ImportError, OSError):
        service = False
    root = (plugin.out.env or os.environ).get("SystemRoot") or "C:\\Windows"
    return service, (Path(root) / "System32" / "odr.exe").is_file()


def _servers_table(plugin, rows: list[dict]) -> dict:
    table = []
    for r in rows:
        values = {"name": r["name"]}
        table.append([
            {"text": r["name"], "sub": r["protocol"]},
            {"text": visible(r["how"])[:300], "sub": ", ".join(r["secrets"]) and "secrets: " + ", ".join(r["secrets"])},
            r["state"],
            {"text": r["tools"], "sub": f"looked at {r['looked']}"},
            r["last"] or "not since the platform started",
            {"form": "mcp-stop" if r["state"] != "stopped" else "mcp-start",
             "title": "Stop" if r["state"] != "stopped" else "Start", "values": values},
            {"form": "mcp-look", "title": "Look at its tools…", "values": values},
            {"form": "mcp-change", "title": "Change…", "values": values},
            {"form": "mcp-secret", "title": "Secrets…", "values": values},
            {"form": "mcp-remove", "title": "Remove…", "values": values},
        ])
    return {"title": "MCP servers",
            "columns": [{"title": "Server"}, {"title": "How"}, {"title": "State"}, {"title": "Tools"},
                        {"title": "Last used"}, *({"title": ""} for _ in range(5))],
            "rows": table,
            "note": (f"A command runs as you, as this plugin's own windowless child, started only when an allowed call "
                     f"needs it and stopped after {int(sv.IDLE_S // 60)} idle minutes. Agents see only what you "
                     "approved of it, by its digest, and granted them."),
            "empty": "No MCP server held: Add a command…, Add an address…, or the Catalogue tab."}


def _forms(plugin) -> list[dict]:
    server = {"name": "name", "label": "Server", "type": "fixed"}
    name = {"name": "name", "label": "Name", "type": "text", "required": True,
            "placeholder": "1 to 24 lowercase letters and digits", "note": "no hyphen; not platform, mcp or liminal"}
    protocol = {"name": "protocol", "label": "Protocol", "type": "choice",
                "choices": [{"value": "legacy", "title": "legacy (initialize)", "note": "2025-11-25 or 2025-06-18"},
                            {"value": "auto", "title": "auto", "note": "server/discover, then initialize"},
                            {"value": "2026-07-28", "title": "2026-07-28 alone"}]}
    return [
        {"id": "mcp-add-command", "hook": "add_command", "title": "Add a command", "submit": "Review",
         "fields": [name, {"name": "program", "label": "Program", "type": "text", "required": True,
                           "note": "a whole path, or a name found on PATH"},
                    {"name": "arguments", "label": "Arguments", "type": "text",
                     "note": "split as a POSIX shell would"},
                    {"name": "folder", "label": "Folder", "type": "text", "note": "a whole path; empty: none"},
                    protocol,
                    {"name": sv.ACCEPT_COMMAND, "type": "accept", "title": "Hold this command?", "yes": "Hold it",
                     "words": f"It is shown whole, one word a line: {sv.RUNS_AS_YOU}."}],
         "confirm": {"title": "Hold {name}?", "words": "Its command is shown whole next.", "yes": "Go on"}},
        {"id": "mcp-add-address", "hook": "add_address", "title": "Add an address", "submit": "Review",
         "fields": [name, {"name": "address", "label": "Address", "type": "text", "required": True,
                           "placeholder": "https://host/mcp"}, protocol,
                    {"name": sv.ACCEPT_REMOTE, "type": "accept", "title": "Reach another machine?", "yes": "Hold it",
                     "words": "What the agents you grant it send goes there."},
                    {"name": sv.ACCEPT_PLAIN, "type": "accept", "title": "Over plain http?", "yes": "Yes",
                     "words": "What it is sent and answers can be read and changed on the way."}],
         "confirm": {"title": "Hold {name}?", "words": "No OAuth is offered in this version.", "yes": "Go on"}},
        {"id": "mcp-change", "hook": "change_server", "title": "Change a server",
         "fields": [server, protocol, {"name": "folder", "label": "Folder", "type": "text"}],
         "confirm": {"title": "Change {name}?", "words": "It is stopped, and started again when needed.",
                     "yes": "Change it"}},
        {"id": "mcp-remove", "hook": "remove_server", "title": "Remove a server", "fields": [server],
         "confirm": {"title": "Remove {name}?", "words": "Its secrets and what you approved of it are forgotten.",
                     "yes": "Remove it", "danger": True}},
        {"id": "mcp-secret", "hook": "set_secret", "title": "A server's secret",
         "fields": [server, {"name": "secret", "label": "Name", "type": "text", "required": True,
                             "note": "1 to 16 capital letters and digits: its variable, for a command"},
                    {"name": "value", "label": "Value", "type": "password", "required": True},
                    {"name": "header", "label": "Header", "type": "text",
                     "note": "for an address: the header it is sent as (Authorization)"}],
         "confirm": {"title": "Keep {secret} for {name}?",
                     "words": "On Windows every program you run can read what Liminal keeps.", "yes": "Keep it"}},
        {"id": "mcp-forget-secret", "hook": "forget_secret", "title": "Forget a secret",
         "fields": [server, {"name": "secret", "label": "Name", "type": "text", "required": True}],
         "confirm": {"title": "Forget {secret}?", "words": "", "yes": "Forget it", "danger": True}},
        {"id": "mcp-look", "hook": "look_tools", "title": "Look at its tools", "fields": [server],
         "confirm": {"title": "Look at {name}'s tools?", "words": "It is started for that, if it does not run.",
                     "yes": "Look"}},
        {"id": "mcp-approve", "hook": "approve_tools", "title": "Approve its tools",
         "fields": [server, {"name": "accept", "type": "accept", "title": "Approve what reads like instructions?",
                             "yes": "Approve", "words": "Some of what it lists was flagged."}],
         "confirm": {"title": "Approve what {name} lists now?",
                     "words": "Each definition by its digest: one that changes is hidden until approved again.",
                     "yes": "Approve"}},
        {"id": "mcp-start", "hook": "start_server", "title": "Start", "fields": [server], "confirm": False},
        {"id": "mcp-stop", "hook": "stop_server", "title": "Stop", "fields": [server], "confirm": False},
        {"id": "mcp-install", "hook": "install_server", "title": "Install from the Catalogue", "submit": "Review",
         "fields": [{"name": "entry", "label": "Server", "type": "fixed"}, name,
                    {"name": "repository", "label": "Repository", "type": "text", "note": "git: its folder"},
                    {"name": "folders", "label": "Folders", "type": "text",
                     "note": "filesystem: whole paths, one a line"},
                    {"name": "agent", "label": "Agent", "type": "text", "note": "memory: whose it is"},
                    {"name": pinned.ACCEPT_LICENCE, "type": "accept", "title": "Accept its licence?",
                     "yes": "Accept and install", "words": "Its size, hosts and licence are said first."}],
         "confirm": {"title": "Install {entry}?", "words": "", "yes": "Go on"}},
        {"id": "mcp-uninstall", "hook": "uninstall_server", "title": "Uninstall", "fields": [
            server, {"name": pinned.ACCEPT_REMOVAL, "type": "accept", "title": "Remove it and its folder?",
                     "yes": "Uninstall", "words": ""}],
         "confirm": {"title": "Uninstall {name}?", "words": "", "yes": "Go on", "danger": True}},
    ]


def main_more(plugin) -> dict:
    rows = plugin.held.rows()
    running = sum(1 for r in rows if r["state"] == "running")
    facts = {"who_this_protects": WHO_THIS_PROTECTS, "endpoint": endpoint(plugin),
             "revisions": ", ".join(rv.ALL), "bridge": " ".join(bridge_command(plugin)),
             "servers": f"{running} running, of {len(rows)} held ({sv.MAX_SERVERS} at most)",
             "on_this_system": odr_words(plugin)}
    if plugin.system == "linux":
        facts["kept"] = ("on Linux what is kept through the login lasts until the Linux platform starts again: agents, "
                         "their tokens and grants, and the servers held, are made again then")
    if plugin.held.problem:
        facts["servers_problem"] = plugin.held.problem
    full = f"{sv.MAX_SERVERS} servers at most" if len(rows) >= sv.MAX_SERVERS else ""
    return {"facts": facts, "tables": [_servers_table(plugin, rows)], "forms": _forms(plugin),
            "actions": [plugin._button("mcp-add-command", "Add a command…", why=full),
                        plugin._button("mcp-add-address", "Add an address…", why=full)]}


def calls_tab(plugin) -> dict:
    rows = [[r["at"], r["agent"] or "none", r["era"], r["method"], visible(r["what"]), r["decision"],
             f"{r['ms']:.0f} ms", r["arguments"]] for r in plugin.calls(200)]
    return {"tables": [{"title": "Calls", "rows": rows,
                        "columns": [{"title": t} for t in ("When", "Agent", "Era", "Method", "Target", "Decision",
                                                           "Took", "Arguments")],
                        "note": ("The last 500 are kept in memory, their arguments masked and cut at 200 characters; "
                                 "home/logs/calls.log holds one line a call, without its arguments."),
                        "empty": "No call yet."}]}


def tools_tab(plugin) -> dict:
    tables = []
    for name in plugin.held.names():
        found = server_tools(plugin, name)
        rows = [[t["name"], t["description"], "approved" if t["approved"] else
                 ("changed: hidden" if t["changed"] else "not approved"), t["suggested"],
                 t["left_out"] or ""] for t in found["tools"]]
        tables.append({"title": f"{name}'s tools", "rows": rows,
                       "columns": [{"title": t} for t in ("Tool", "Description", "Approved", "Suggests", "Left out")],
                       "note": f"looked at {found['looked']}", "empty": "Look at its tools… first.",
                       "actions": [{"form": "mcp-approve", "title": "Approve its tools…", "values": {"name": name}}]})
    return {"tables": tables, "forms": _forms(plugin)}


def catalogue_tab(plugin) -> dict:
    rows = []
    for e in catalogue_rows(plugin):
        rows.append([{"text": e["title"], "sub": e["package"]}, f"{e['size']:,} bytes", ", ".join(e["hosts"]),
                     e["licence"], e["reaches"], "; ".join(e["advisories"]),
                     {"form": "mcp-install", "title": "Install…", "values": {"entry": e["id"], "name": e["id"]},
                      **({"disabled": True, "note": e["problem"]} if e["problem"] else {})}])
    return {"tables": [{"title": "Catalogue", "rows": rows,
                        "columns": [{"title": t} for t in ("Server", "Size", "Hosts", "Licence", "Reaches",
                                                           "Advisories", "")],
                        "note": "Left out: " + "; ".join(pinned.LEFT_OUT)}], "forms": _forms(plugin)}


# -- the Catalogue's install ----------------------------------------------------------------------------------------
def memory_file(plugin, owner: str) -> Path:
    """An agent's knowledge graph, the memory server's file: home/memory/<agent>.jsonl, its folder made. It lies
    outside home/servers/ (0.1.1; the review of item 14, P3-4), where each server's own folder is, so that no
    server's Uninstall, one named "memory" (the Catalogue's name for it) among them, removes any agent's memory."""
    folder = Path(plugin.home) / "memory"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{owner}.jsonl"


def install(plugin, entry_id, name, repository, folders, agent, accept_licence, log) -> dict:
    entry = pinned.entry_of(entry_id)
    if entry.id == "memory":
        owner = str(agent or "").strip().lower()
        if plugin.client_of(owner) is None:
            raise Refusal("the memory server is one agent's: name an agent of this plugin's")
        server = sv.name_of(name or ("mem" + owner)[:24])
    else:
        owner = ""
        server = sv.name_of(name or entry.id)
    repo = str(repository or "").strip()
    chosen = [f.strip() for f in str(folders or "").splitlines() if f.strip()]
    if entry.id == "git" and (not repo or not Path(repo).is_absolute() or not (Path(repo) / ".git").exists()):
        raise Refusal("the git server serves one repository: give its folder, a whole path holding .git")
    if entry.id == "filesystem" and (not chosen or not all(Path(f).is_absolute() and Path(f).is_dir()
                                                          for f in chosen)):
        raise Refusal("the filesystem server serves the folders you choose: whole paths of folders, one a line")
    if server in plugin.held.defs:
        raise Refusal(f"{server} is a server here already")
    problem = pinned.runtime_problem(entry)
    if problem:
        raise Refusal(problem)
    pinned.ask_install(entry, accept_licence)
    say = log if callable(log) else (lambda line: None)
    cancel = plugin.cancel_of(log)
    for line in pinned.offer_words(entry):
        say(line)
    into = plugin.home / "servers" / server / entry.version
    if entry.kind == "python":
        lines = pinned.python_install(plugin, entry, into, uv_program=runtime(plugin, "uv", say, cancel), log=say,
                                      cancel=cancel)
        node_program = ""
    else:
        node_program, npm_cli = runtime(plugin, "node", say, cancel)
        lines = pinned.node_install(plugin, entry, into, node_program=node_program, npm_cli=npm_cli, log=say,
                                    cancel=cancel)
    memory = str(memory_file(plugin, owner)) if entry.id == "memory" else ""
    argv, env = pinned.command_of(entry, into, plugin.system, repository=repo, folders=chosen, memory_file=memory,
                                  node_program=str(node_program))
    plugin.held.hold_installed(server, entry, argv, env, owner, repo, chosen)
    return plugin._reply(f"{entry.title} installed and held as {server}", True,
                         [*lines, "Look at its tools… and approve them before an agent sees them"])


def runtime(plugin, kind: str, log, cancel):
    """The runtime an entry installs on: uv's program, or Node.js's node and npm-cli.js; fetched, checked and unpacked
    into the plugin's folder the first time. Refused in words while none is pinned."""
    from liminal_libs.machines import node, uv

    source = pinned.UV if kind == "uv" else pinned.NODE
    if source is None:
        raise Refusal(f"this release pins no {kind}: nothing is installed")
    folder = plugin.home / "runtimes" / kind
    if kind == "uv":
        program = uv.program_in(folder, plugin.system == "windows")
        if not program.is_file():
            got = plugin.fetch(source, log=log, cancel=cancel)
            plugin.unpack(got, folder, log=log, cancel=cancel, strip=uv.strip_of(source.name))
        return program
    try:
        return node.programs(folder, plugin.system, source.name)
    except Exception:  # noqa: BLE001 - not unpacked yet
        got = plugin.fetch(source, log=log, cancel=cancel)
        plugin.unpack(got, folder, log=log, cancel=cancel, strip=node.STRIP)
        return node.programs(folder, plugin.system, source.name)
