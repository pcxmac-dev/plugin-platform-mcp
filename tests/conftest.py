"""What every test here shares.

Nothing real is reached (the library's own guard, tests/conftest.py's `no_outside`, made autouse here): a process
started, a connection opened, a socket bound or a name resolved raises `Reached`, a BaseException that no `except
Exception` of the code under test can swallow, and every reach is noted and fails the test at its end too. The
plugin's folder is a temporary one. Nothing is installed, downloaded or started: the plugin is driven with stand-ins
for the platform (its plugins, their statuses, Connections and traffic), its login (pairs in memory), who asks
(protocol.asker), the clock, and the waits of a held call."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from pathlib import Path

import pytest

try:
    import requests  # noqa: F401 - imported before any guard: urllib3 binds a socket of its own when first imported
except ImportError:  # (not every run has it)
    pass

import plugin_platform_mcp as plugin
from liminal_libs import mounts
from liminal_libs.apps.authorization import Login, Unauthorized, pair_name, variable_name
from liminal_libs.apps.traffic import Traffic
from liminal_libs.machines import protocol
from liminal_libs.machines.ai import Outside

# -- the guard (the library's tests/conftest.py, made autouse) ---------------------------------------------------------
STOOD_IN = [
    (subprocess, "subprocess", ("Popen", "run", "call", "check_call", "check_output", "getoutput", "getstatusoutput",
                                "_fork_exec")),
    (os, "os", ("system", "startfile", "posix_spawn", "posix_spawnp", "spawnv", "spawnve", "spawnvp", "spawnvpe",
                "fork", "forkpty", "execv", "execve")),
    (socket, "socket", ("create_connection", "create_server", "socketpair", "getaddrinfo", "gethostbyname",
                        "gethostbyname_ex", "gethostbyaddr", "getnameinfo")),
    (socket.socket, "socket.socket", ("connect", "connect_ex", "bind", "listen", "sendto", "sendmsg")),
]
if os.name == "nt":
    import _winapi

    STOOD_IN.append((_winapi, "_winapi", ("CreateProcess",)))
else:
    import _posixsubprocess

    STOOD_IN.append((_posixsubprocess, "_posixsubprocess", ("fork_exec",)))


class Reached(BaseException):
    """A test reached for real what it must stand in for."""


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    reached: list[str] = []

    def refuse(what):
        def stand_in(*args, **kwargs):
            __tracebackhide__ = True
            reached.append(f"{what} {args[:1]!r}"[:300])
            raise Reached(f"the test reached {what} for real: give the code a stand-in")
        return stand_in

    for owner, said, names in STOOD_IN:
        for name in names:
            if hasattr(owner, name):
                monkeypatch.setattr(owner, name, refuse(f"{said}.{name}"))
    yield reached
    assert not reached, f"the test reached the outside for real: {reached}"


LOG_DIR = "log"  # each test's own log folder, under its tmp_path


@pytest.fixture(autouse=True)
def not_this_machine(monkeypatch, tmp_path):
    """The platform's folder a temporary one, no pair of Liminal's in the environment, every folder this system's.
    0.1.3 (O17, the T43 verify3's item 2): the log folder each test's own too, `tmp_path/log` (LIMINAL_LOG_DIR, pinned
    with LIMINAL_LOG_PINNED=1, as the library's test guard pins the run's: an unpinned folder is no test's own, and
    under pytest the library would write to one folder for the whole test process, `%TEMP%/liminal-test-log/<pid>`).
    So the calls log a test reads (`<log folder>/plugin-mcp/children/calls.log` on liminal-libs 1.118.0) holds that
    test's calls alone: a check that a call is in it cannot pass on an earlier test's line."""
    monkeypatch.setattr(mounts, "foreign", lambda path, *a, **k: False)
    for name in list(os.environ):
        if name.upper().startswith("LIMINAL_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LIMINAL_PLATFORM_DIR", str(tmp_path / "platform"))
    monkeypatch.setenv("LIMINAL_LOG_DIR", str(tmp_path / LOG_DIR))
    monkeypatch.setenv("LIMINAL_LOG_PINNED", "1")


# -- the platform, its login, who asks ---------------------------------------------------------------------------------
class Pairs(Login):
    """The platform's login as a test has it: pairs kept in memory."""

    def __init__(self):
        self.kept: dict[str, str] = {}

    def user(self) -> dict:
        return {"name": "someone"}

    def vector(self, name: str) -> str:
        variable = variable_name(name)
        if variable not in self.kept:
            raise Unauthorized(f"no {name}", 404)
        return self.kept[variable]

    def names(self) -> set[str]:
        return {pair_name(v) for v in self.kept}

    def save(self, variable: str, value: str | None) -> str:
        if value is None:
            self.kept.pop(variable, None)
        else:
            self.kept[variable] = value
        return "the test's pairs"


STATUSES = {
    "docker": {"valid": True, "summary": "2 containers", "engine": "29.1"},
    "hw-stats": {"valid": True, "summary": "RTX 5090", "secret_looking": "nothing here"},
}


class App:
    """The platform as the MCP plugin sees it: its plugins' faces, their statuses asked by name (each ask noted), the
    Connections picture and its traffic. A protocol plugin ("gate") and the MCP plugin itself are among the faces."""

    def __init__(self):
        self.traffic = Traffic()
        self.asked: list[tuple[str, str, tuple]] = []
        self.statuses = json.loads(json.dumps(STATUSES))

    def plugins(self) -> dict:
        faces = {n: {"name": n, "kind": "machine", "hooks": {"present": "()", "status": "()", "refresh": "()",
                                                            "change": "(x)"}} for n in self.statuses}
        faces["gate"] = {"name": "gate", "kind": "machine", "hooks": {"status": "()", "rpc": "(...)"}}
        faces["mcp"] = {"name": "mcp", "kind": "machine", "hooks": {"status": "()", "rpc": "(...)"}}
        faces["massive"] = {"name": "massive", "kind": "source", "hooks": {"status": "()"}}
        return faces

    def ask(self, name: str, hook: str, *args):
        self.asked.append((name, hook, args))
        if hook == "status" and name in self.statuses:
            return json.loads(json.dumps(self.statuses[name]))
        raise LookupError(f"{name} offers no {hook!r} here")

    def connections(self, last: int = 200) -> dict:
        self.asked.append(("", "connections", ()))
        return {"nodes": [{"id": "platform"}], "edges": []}


class Who:
    """Who asks, as the platform would hand it over (protocol.asker's stand-in)."""

    def __init__(self):
        self.who: str | None = "page"

    def __call__(self) -> str | None:
        return self.who


class Clock:
    def __init__(self, now: float = 1_800_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class Waits:
    """A held call's waits, the test's: each noted (a call has reached its wait), then waited out on the call's own
    event, a bounded real time, so a test that never answers fails rather than hangs."""

    def __init__(self):
        self.seen = threading.Condition()
        self.arrived = 0

    def __call__(self, event: threading.Event, seconds: float) -> bool:
        with self.seen:
            self.arrived += 1
            self.seen.notify_all()
        if not event.wait(10):
            raise AssertionError("a held call was never answered")
        return True

    def until(self, n: int) -> None:
        with self.seen:
            assert self.seen.wait_for(lambda: self.arrived >= n, 10), f"{n} calls never came to wait"


class Conn:
    def __init__(self, local: str, pid: int, state: str = "listening"):
        self.local, self.pid, self.state = local, pid, state


class Probe:
    """This machine's socket table as a test has it: WSL's relay holding 9000 on loopback, a program of the user's on
    this machine's LAN address."""

    def __init__(self):
        self.table = [Conn("127.0.0.1:9000", 77), Conn("192.168.1.20:5000", 88), Conn("0.0.0.0:445", 4)]

    def connections(self):
        return list(self.table)

    def program_names(self, pids):
        return {77: "wslrelay.exe", 88: "python.exe", 4: "System"}


class Rig:
    """A plugin attached to the stand-in platform, with who asks, the clock and a held call's waits the test's."""

    def __init__(self, tmp_path: Path, who: Who, system: str = "windows"):
        self.clock = Clock()
        self.who = who
        self.app = App()
        self.login = Pairs()
        self.plugin = plugin.McpPlugin(Outside(env={}, system=system, home=tmp_path / "mcp", clock=self.clock,
                                                probe=Probe()))
        self.waits = Waits()
        self.plugin.waits = self.waits
        self.plugin.attach(self.app, self.login)

    def agent(self, name: str = "hand", **grants) -> str:
        """An agent added from the page, granted `grants` ({what: how}, "__" for ":"), with a token shown once: the
        token."""
        self.who.who = "page"
        self.plugin.add_client(name, name.title())
        for what, how in grants.items():
            self.plugin.grant(name, what.replace("__", ":"), how)
        token = self.plugin.token_once(name, accept_shown=True)["token"]
        self.who.who = None
        return token

    def post(self, token: str, body, **headers) -> tuple:
        heard = {"authorization": f"Bearer {token}", **{k.replace("_", "-").lower(): v for k, v in headers.items()}}
        return self.plugin.rpc("POST", heard, body, lambda: False)

    def initialize(self, token: str, version: str = "2025-11-25") -> str:
        status, data, headers = self.post(token, {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                                  "params": {"protocolVersion": version, "capabilities": {},
                                                             "clientInfo": {"name": "t", "version": "1"}}})
        assert status == 200, data
        return headers["Mcp-Session-Id"]


@pytest.fixture
def who(monkeypatch):
    w = Who()
    monkeypatch.setattr(protocol, "asker", w)
    return w


@pytest.fixture
def rig(tmp_path, who):
    return Rig(tmp_path, who)


def modern_body(method: str, rid=1, params=None, version: str = "2026-07-28") -> dict:
    p = dict(params or {})
    p["_meta"] = {"io.modelcontextprotocol/protocolVersion": version,
                  "io.modelcontextprotocol/clientCapabilities": {}, **(p.get("_meta") or {})}
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": p}
