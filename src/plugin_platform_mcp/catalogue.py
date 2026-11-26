"""The Catalogue: MCP's reference servers, pinned, installed only on a click, their size, hosts and licence said
first (the checks made before the build, C-M1.3a to C-M1.3e; servers tag v2.5.0).

- git (mcp-server-git 2026.11.18, MIT; CVE-2025-68143, -68144 and -68145 fixed by 2025.12.18) and time
  (mcp-server-time 2026.11.18): each wheel fetched and checked against its pinned size and sha256, then
  `uv pip install --no-build` of it into an environment of its own. What uv resolves besides it comes from PyPI,
  unchecked by any sum pinned here.
- filesystem (@modelcontextprotocol/server-filesystem 2.4.0; CVE-2025-53109 and -53110 fixed in 2025.7.1) and memory
  (@modelcontextprotocol/server-memory 2.2.1), on a private Node.js 24: `npm install --ignore-scripts --no-audit
  --no-fund` of the pinned package, its sha512 checked against npm's lock; the lock kept and a repair made with
  `npm ci --ignore-scripts` from it. Their dependencies are not pinned here.

The guards: the git server always starts with --repository <the folder chosen at install>, one server a repository;
the filesystem server serves the folders chosen, with --confine-roots and each folder's .git read-only
(--read-only-dir), and the gateway refuses any of its calls whose path has a .git segment; granting one agent both
the git server and a filesystem folder holding that repository is warned of twice; the memory server runs once for
each agent, with a file of its own (MEMORY_FILE_PATH). The fetch server is left out: it reaches any address an agent
names. The registry is not searched.

What this release cannot do yet: neither uv's nor Node.js 24's archive is pinned in it (their sums were not read
before the build), so Install… is refused in words, naming that, until they are."""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from liminal_libs.machines import node, uv
from liminal_libs.machines.ai import Refusal, exactly
from liminal_libs.machines.download import Source

PYPI_FILES = "https://" + "files.pythonhosted.org/packages/py3/m/"
NPM = "https://" + "registry.npmjs.org/"
REPO = "https://" + "github.com/modelcontextprotocol/servers"
APACHE_MIT = ("the servers repository's LICENSE: Apache-2.0 for new or relicensed parts, MIT for the rest (its "
              "folder holds no licence of its own)")
ACCEPT_LICENCE = "accept_licence"
ACCEPT_REMOVAL = "accept_removal"
ACCEPT_BOTH = "accept_both"


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    kind: str  # "python" or "node"
    package: str
    version: str
    licence: str
    size: int  # bytes of what is fetched (a wheel), or of the package unpacked (npm's)
    hosts: tuple[str, ...]
    reaches: str
    sha256: str = ""  # a wheel's
    integrity: str = ""  # an npm package's sha512, as the registry gives it
    file: str = ""  # a wheel's name
    program: str = ""  # its command, once installed
    advisories: tuple[str, ...] = ()
    asks: tuple[str, ...] = field(default_factory=tuple)  # what Install… asks: "repository", "folders", "agent"


ENTRIES = (
    Entry("git", "Git", "python", "mcp-server-git", "2026.11.18", "MIT", 38_999,
          ("pypi.org", "files.pythonhosted.org"), "one repository's history and working tree: it reads, stages and "
          "commits there", sha256="4a1b5ee4edbc657eddec4b3ba809e458b50a03150f0295c3eaad426c8a19ffc2",
          file="mcp_server_git-2026.11.18-py3-none-any.whl", program="mcp-server-git",
          advisories=("CVE-2025-68143", "CVE-2025-68144", "CVE-2025-68145: fixed by 2025.12.18"),
          asks=("repository",)),
    Entry("time", "Time", "python", "mcp-server-time", "2026.11.18", APACHE_MIT, 14_047,
          ("pypi.org", "files.pythonhosted.org"), "this machine's clock and time zones: nothing else",
          sha256="acb3ba2e0faf812ce49989fbe74d363501cf7720c8d7a103debef9815e838a34",
          file="mcp_server_time-2026.11.18-py3-none-any.whl", program="mcp-server-time"),
    Entry("filesystem", "Filesystem", "node", "@modelcontextprotocol/server-filesystem", "2.4.0", APACHE_MIT, 227_330,
          ("registry.npmjs.org",), "the folders you choose: it reads and writes files there",
          integrity="sha512-BoT8Gws5MsetfAey4vDyuzy8WYQES6mGYLSShuqSNGAC0X0NBV4p78/R78KfW4RkxtWz+zxhS9jwhzJrQUTt2Q==",
          program="mcp-server-filesystem",
          advisories=("CVE-2025-53109", "CVE-2025-53110: fixed in 2025.7.1"), asks=("folders",)),
    Entry("memory", "Memory", "node", "@modelcontextprotocol/server-memory", "2.2.1", APACHE_MIT, 95_977,
          ("registry.npmjs.org",), "a knowledge graph in a file of its own, one for each agent",
          integrity="sha512-MMk597vxcPbnDvHYJ5aw+ODXrVnxJvZuL0K1MpX5uOg9EBmO4Tbz7q0VezVG7fIq9Woas9HM7UNC4T4iUTYI8A==",
          program="mcp-server-memory", asks=("agent",)),
)
BY_ID = {e.id: e for e in ENTRIES}
LEFT_OUT = ("fetch: it reaches any address an agent names", "the registry's search: a preview serving metadata alone")

# The runtimes the catalogue installs on. Not pinned in this release: their sums were not read before the build.
UV: Source | None = None
NODE: Source | None = None


def entry_of(id_) -> Entry:
    found = BY_ID.get(str(id_ or "").strip().lower())
    if found is None:
        raise Refusal(f"the Catalogue holds {', '.join(BY_ID)}, not {str(id_)[:40]!r}")
    return found


def wheel(entry: Entry) -> Source:
    """A Python entry's wheel, pinned by its size and sha256."""
    return Source(f"{PYPI_FILES}{entry.package}/{entry.file}", entry.file, entry.size, entry.sha256,
                  ("files.pythonhosted.org",))


def pin(entry: Entry) -> node.Pin:
    return node.Pin(entry.package, entry.version, entry.integrity)


def runtime_problem(entry: Entry) -> str:
    """"" or why an entry cannot be installed from here yet, in words."""
    if entry.kind == "python" and UV is None:
        return ("this release pins no copy of uv (its archive's sum was not read before the build): the Python "
                "servers are installed once one is pinned")
    if entry.kind == "node" and NODE is None:
        return ("this release pins no Node.js 24 (its archive's sum was not read before the build): the Node.js "
                "servers are installed once one is pinned")
    return ""


def offer_words(entry: Entry) -> list[str]:
    """What is said before an install: its size, its hosts, its licence, what it reaches, its advisories."""
    size = f"{entry.size:,} bytes" + (" (the wheel)" if entry.kind == "python" else " unpacked")
    deps = ("what uv resolves beside it comes from PyPI, unchecked by any sum pinned here" if entry.kind == "python"
            else "its dependencies are resolved by npm on the day, checked against the registry's sums alone")
    return [f"{entry.package} {entry.version}: {size}, from {', '.join(entry.hosts)}", f"its licence: {entry.licence}",
            f"it reaches {entry.reaches}", deps, *(f"advisory: {a}" for a in entry.advisories)]


# -- the guards -------------------------------------------------------------------------------------------------------
GIT_SEGMENT = re.compile(r"(^|[\\/])\.git([\\/]|$)", re.I)
SHORT_NAME = re.compile(r"~\d")  # an 8.3 name (GIT~1 for .git) names a folder the text does not
DRIVE = re.compile(r"^[A-Za-z]:")
MAX_WALK = 20000  # folders looked through for nested repositories, at most
SKIP_WALK = frozenset({".git", "node_modules"})


def _paths(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [p for v in value.values() for p in _paths(v)]
    if isinstance(value, list):
        return [p for v in value for p in _paths(v)]
    return []


def _hidden_name(text: str) -> bool:
    """Whether a path names a folder otherwise than by its plain name, as Windows reads it: an 8.3 short name (GIT~1),
    a segment ending in a dot or a space (".git." is .git), or a stream after a colon (".git::$INDEX_ALLOCATION")."""
    for segment in re.split(r"[\\/]", DRIVE.sub("", text, count=1)):
        if SHORT_NAME.search(segment) or ":" in segment:
            return True
        if segment not in ("", ".", "..") and segment[-1] in ". ":
            return True
    return False


def guard(definition: Mapping, tool: str, arguments) -> str:  # noqa: ARG001 - every tool of it is guarded alike
    """"" or why a call of a held server is refused before it is sent: a filesystem server's call naming a path with
    a .git segment (a .git/config written through it would run through the git server's git_add), or naming a folder
    otherwise than by its plain name (a short name, a trailing dot or space, a stream), which the text cannot read."""
    if definition.get("entry") == "filesystem":
        for text in _paths(arguments):
            if GIT_SEGMENT.search(text):
                return "the filesystem server is never handed a path inside a .git folder: nothing was done"
            if _hidden_name(text):
                return ("the filesystem server is handed paths by their plain names only (no short name like GIT~1, "
                        "no trailing dot or space, no stream): nothing was done")
    return ""


def git_folders(folders, repositories=()) -> list[str]:
    """Every .git folder a filesystem server's folders hold, made read only for it: those found under the folders
    (MAX_WALK folders looked through at most, never inside a .git or node_modules), then each held git server's
    repository's that lies within them."""
    found: list[str] = []
    seen: set[str] = set()

    def add(path) -> None:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            found.append(str(path))

    left = MAX_WALK
    for folder in folders:
        for here, dirs, _ in os.walk(folder):
            left -= 1
            if ".git" in dirs and os.path.isdir(os.path.join(here, ".git")):
                add(Path(here) / ".git")
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_WALK]
            if left <= 0:
                dirs[:] = []
        if left <= 0:
            break
    for repo in repositories:
        if repo and overlaps(repo, folders) and (Path(repo) / ".git").is_dir():
            add(Path(repo) / ".git")
    return found


def read_only_argv(definition: Mapping, repositories=()) -> list[str]:
    """A held filesystem server's command as it is started: its read-only .git folders found again (a repository
    made or a git server held since its install is made read only too). Any other command as it is held."""
    argv = list(definition.get("argv") or [])
    folders = list(definition.get("folders") or [])
    if definition.get("entry") != "filesystem" or not folders or "--confine-roots" not in argv:
        return argv
    head = argv[:argv.index("--confine-roots") + 1]
    pairs = [w for g in git_folders(folders, repositories) for w in ("--read-only-dir", g)]
    return [*head, *pairs, *(str(f) for f in folders)]


def overlaps(git_repository: str, folders) -> bool:
    """Whether a filesystem server's folders hold the git server's repository (or lie inside it)."""
    repo = os.path.normcase(os.path.abspath(git_repository))
    for folder in folders:
        f = os.path.normcase(os.path.abspath(folder))
        if repo == f or repo.startswith(f.rstrip("\\/") + os.sep) or f.startswith(repo.rstrip("\\/") + os.sep):
            return True
    return False


# -- the commands -----------------------------------------------------------------------------------------------------
def command_of(entry: Entry, installed: Path, system: str, *, repository: str = "", folders=(),
               memory_file: str = "", node_program: str = "") -> tuple[list[str], dict[str, str]]:
    """An installed entry's command and the variables it is given."""
    windows = system == "windows"
    if entry.kind == "python":
        scripts = installed / "venv" / ("Scripts" if windows else "bin")
        argv = [str(scripts / (entry.program + (".exe" if windows else "")))]
        if entry.id == "git":
            if not repository:
                raise Refusal("the git server serves one repository: choose its folder")
            argv += ["--repository", repository]
        return argv, {}
    entry_js = installed / "node_modules" / Path(*entry.package.split("/")) / "dist" / "index.js"
    argv = [node_program, str(entry_js)]
    env: dict[str, str] = {}
    if entry.id == "filesystem":
        if not folders:
            raise Refusal("the filesystem server serves the folders you choose: choose one at least")
        argv.append("--confine-roots")
        for found in git_folders(folders, [repository] if repository else ()):
            argv += ["--read-only-dir", found]
        argv += [str(f) for f in folders]
    elif entry.id == "memory":
        env["MEMORY_FILE_PATH"] = memory_file
    return argv, env


def python_install(plugin, entry: Entry, into: Path, *, uv_program, log, cancel, stream=None) -> list[str]:
    """A Python entry installed into `into`: its wheel fetched and checked, an environment made, the wheel installed
    with --no-build."""
    got = plugin.fetch(wheel(entry), log=log, cancel=cancel)
    env = uv.child_env(plugin.home, base=plugin.out.env, system=plugin.system)
    venv = uv.venv(uv_program, into / "venv", "3.12", env=env, log=log, cancel=cancel, stream=stream)
    uv.pip_install(uv_program, venv, [str(got)], env=env, log=log, cancel=cancel, extra=("--no-build",),
                   stream=stream)
    return [f"{entry.package} {entry.version} installed into {into}, its wheel checked against its pinned sum"]


def node_install(plugin, entry: Entry, into: Path, *, node_program, npm_cli, log, cancel, stream=None,
                 fresh: bool = False) -> list[str]:
    """A Node.js entry installed into `into` by npm, its sha512 checked against npm's lock; from the lock kept at its
    first install when there is one (npm ci)."""
    cache, npmrc = plugin.home / "downloads" / "npm", node.write_npmrc(plugin.home)
    env = node.child_env(cache, npmrc, NPM, base=plugin.out.env, system=plugin.system)
    kept = node.lock_folder(plugin.home, pin(entry))
    return node.put(node_program, npm_cli, into, pin(entry), kept=kept, env=env, log=log, cancel=cancel,
                    command=entry.program, fresh=fresh, stream=stream)


def ask_install(entry: Entry, accept_licence) -> None:
    """The offer said first, then the licence accepted (a Refusal naming accept_licence until it is)."""
    if not exactly(accept_licence):
        raise Refusal("\n".join([f"Install {entry.title} ({entry.package} {entry.version})?", *offer_words(entry)]),
                      accept=ACCEPT_LICENCE)
