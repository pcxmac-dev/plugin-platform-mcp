"""The MCP servers it holds: their definitions, kept through the login, the checks of what is added, their secrets,
their approved definitions, and each one as an origin of what agents are shown.

Kept through the login (instances.MAX_KEPT characters each at most):

- LIMINAL_AI_MCP_SERVERS: the names of the servers held, MAX_SERVERS at most.
- LIMINAL_AI_MCP_SERVER_<S>: one server's definition, DEF_CHARS at most: a command (its program, its arguments, its
  folder) or an address, its protocol (legacy, auto or 2026-07-28), and the names of its secrets with where each goes.
- LIMINAL_AI_MCP_SERVER_<S>_APPROVED: what the user approved of it, {16 hex of the sha256 of a name: 24 hex of the
  sha256 of its canonical definition} for its tools, its prompts and its resources, APPROVED_MOST of each.
- LIMINAL_AI_MCP_SERVER_<S>_SECRET_<N>: one secret of a server's (N of [A-Z0-9], 1 to 16), handed to that server alone
  (its environment, or a header). On Windows these, like every pair of Liminal's, can be read by every program you run.

Names are [a-z0-9], 1 to 24 (a pair's name turns '-' into '_', so a hyphen could make two names one), and never
platform, mcp, liminal or page. A command is asked twice, its second confirmation showing it whole, one word a line;
a launcher that fetches code at each start (npx, npm exec, uvx, pipx run, bunx, dlx) is named there. An address is
asked twice too, plain http once more; refused: Liminal's own app ports, a port WSL's relay holds here, a loopback,
unspecified, link-local or multicast address, a cloud's metadata address and an address of this machine's."""
from __future__ import annotations

import ipaddress
import json
import re
import shlex
import threading
import time
import urllib.parse
from collections.abc import Mapping
from pathlib import Path

from liminal_libs import instances
from liminal_libs.machines import children
from liminal_libs.machines.ai import Refusal, exactly
from liminal_libs.machines.children import Launch
from liminal_libs.machines.protocol import RESERVED

from . import policy, upstream

NAME = re.compile(r"^[a-z0-9]{1,24}$")
SECRET = re.compile(r"^[A-Z0-9]{1,16}$")
HEADER = re.compile(r"^[A-Za-z0-9-]{1,64}$")
MAX_SERVERS = 16
DEF_CHARS = 2000
APPROVED_MOST = 256
SECRETS_MOST = 8  # secrets of one server at most
PROTOCOLS = ("legacy", "auto", "2026-07-28")
IDLE_S = 600.0  # a server of its own is stopped after this long unused
GRACE_S = 8.0  # what it is given to end once its input is closed
LIMINAL_PORTS = (8765, 8775, 8785, 8795, 9765, 9775, 9785, 9795)
METADATA = ("169.254.169.254", "fd00:ec2::254", "100.100.100.200")
LAUNCHERS = (("npx",), ("bunx",), ("uvx",), ("npm", "exec"), ("pipx", "run"), ("pnpm", "dlx"), ("yarn", "dlx"),
             ("bun", "x"), ("pnpm", "exec"))
KEEP_WINDOWS = ("PATH", "SystemRoot", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA")
KEEP_LINUX = ("PATH", "HOME", "LANG", "TMPDIR")
RUNS_AS_YOU = "it runs code as you, with your rights"
ACCEPT_COMMAND = "accept_command"
ACCEPT_REMOTE = "accept_remote"
ACCEPT_PLAIN = "accept_plain"


# -- names, definitions, words ----------------------------------------------------------------------------------------
def name_of(name) -> str:
    text = str(name if name is not None else "").strip().lower()
    if not NAME.fullmatch(text):
        raise Refusal("a server's name is 1 to 24 lowercase letters and digits, with no hyphen: not "
                      f"{str(name if name is not None else '')[:40]!r}")
    if text in RESERVED:
        raise Refusal(f"{text} is a name no server takes here ({', '.join(RESERVED)})")
    return text


def program_word(word: str) -> str:
    """A program by its bare name, lowercase: C:/tools/npx.cmd as npx."""
    name = str(word).replace("\\", "/").rsplit("/", 1)[-1].lower()
    for end in (".exe", ".cmd", ".bat", ".ps1"):
        if name.endswith(end):
            return name[:-len(end)]
    return name


def launcher(argv) -> str:
    """"" or the launcher a command starts, which fetches code at each start: "npx", "npm exec", ..."""
    words = [program_word(argv[0]), *(str(a).lower() for a in argv[1:2])] if argv else []
    for found in LAUNCHERS:
        if tuple(words[:len(found)]) == found:
            return " ".join(found)
    return ""


def split_arguments(text) -> list[str]:
    """Arguments as typed, split as a POSIX shell would; a Refusal for what does not split."""
    try:
        return shlex.split(str(text or ""), posix=True)
    except ValueError as e:
        raise Refusal(f"its arguments do not split as a shell would ({e}): quote them") from None


def command_lines(argv) -> list[str]:
    """A command shown whole: one word a line, every character shown."""
    from liminal_libs.machines.protocol import visible
    return [f"{i}: {visible(w)}" for i, w in enumerate(argv)]


def definition_text(definition: Mapping) -> str:
    text = json.dumps({"v": 1, **definition}, separators=(",", ":"), ensure_ascii=True, sort_keys=True)
    if len(text) > DEF_CHARS:
        raise Refusal(f"a server's definition is {DEF_CHARS:,} characters at most, and this one is {len(text):,}")
    return text


def definition_of(text) -> dict | None:
    """A kept definition, checked: None when it cannot be read."""
    try:
        raw = json.loads(text) if text else None
    except ValueError:
        return None
    if not isinstance(raw, dict) or raw.get("how") not in ("command", "address"):
        return None
    if raw.get("protocol") not in PROTOCOLS:
        return None
    secrets = raw.get("secrets") if isinstance(raw.get("secrets"), dict) else {}
    out = {"how": raw["how"], "protocol": raw["protocol"],
           "secrets": {k: v for k, v in secrets.items() if isinstance(k, str) and SECRET.fullmatch(k)
                       and isinstance(v, str) and (not v or HEADER.fullmatch(v))}}
    for key in ("entry", "agent", "repository"):  # what the Catalogue's install says of it
        if isinstance(raw.get(key), str) and raw[key]:
            out[key] = raw[key]
    env = raw.get("env") if isinstance(raw.get("env"), dict) else {}
    out["env"] = {k: v for k, v in env.items() if isinstance(k, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", k)
                  and isinstance(v, str)}
    if isinstance(raw.get("folders"), list):
        out["folders"] = [f for f in raw["folders"] if isinstance(f, str)]
    if raw["how"] == "command":
        argv = raw.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
            return None
        out.update(argv=list(argv), folder=str(raw.get("folder") or ""))
    else:
        url = raw.get("url")
        if not isinstance(url, str) or urllib.parse.urlsplit(url).scheme not in ("https", "http"):
            return None
        out.update(url=url, lan=bool(raw.get("lan")))
    return out


def how_words(d: Mapping) -> str:
    if d["how"] == "command":
        return "a command: " + " ".join(shlex.quote(a) for a in d["argv"])
    return f"an address: {d['url']}"


# -- addresses --------------------------------------------------------------------------------------------------------
def ip_problem(address: str, own: set[str] | None = None) -> str:
    """"" or why a server may not be reached at this address, in words."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return "it is not an address"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if str(ip) in METADATA:
        return "it is a cloud's metadata address"
    if ip.is_loopback:
        return "it is this machine's loopback: add a server of this machine as a command"
    if ip.is_unspecified:
        return "it names no machine"
    if ip.is_link_local:
        return "it is a link-local address (cloud metadata among them)"
    if ip.is_multicast:
        return "it is a multicast address"
    if own and str(ip) in own:
        return "it is an address of this machine's: add a server of this machine as a command"
    return ""


LAN = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
                                              "fc00::/7"))


def is_lan(address: str) -> bool:
    """Whether an address is one of a local network's (RFC 1918, carrier-grade NAT, unique local IPv6)."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return any(ip.version == net.version and ip in net for net in LAN)


def address_problem(url: str, relay_ports: set[int], own: set[str]) -> tuple[str, str, int, bool]:
    """A server's address checked: ("" or why it is refused, its host, its port, whether its scheme is plain http)."""
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return "an address is https:// (or http://) and a host", "", 0, False
    if parts.username or parts.password:
        return "an address holds no name or password: a secret goes in Secrets…", "", 0, False
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return "its port is not a number from 1 to 65535", "", 0, False
    host = parts.hostname
    if port in LIMINAL_PORTS:
        return f"{port} is one of Liminal's own apps' ports: never an MCP server's here", host, port, False
    if port in relay_ports:
        return f"{port} is held here by WSL's relay: it is a program of the Linux system's", host, port, False
    if host.lower() in ("localhost", "localhost.localdomain") or host.lower().endswith(".localhost"):
        return "it is this machine: add a server of this machine as a command", host, port, False
    try:
        ipaddress.ip_address(host)
        why = ip_problem(host, own)
    except ValueError:
        why = ""
    return why, host, port, parts.scheme == "http"


# -- a server that runs -----------------------------------------------------------------------------------------------
class Running:
    """A held server as it is now: its client, its child (a command's), when it was last used."""

    def __init__(self, name: str, client: upstream.Client, child=None):
        self.name, self.client, self.child = name, client, child
        self.last = time.monotonic()
        self.checked = False  # its live list checked against what was approved, before its first call


class ServerOrigin:
    """A held server as an origin of what agents are shown: what of its catalogue the user approved, and its calls."""

    def __init__(self, plugin, name: str):
        self.plugin, self.name = plugin, name

    def _approved(self, kind: str) -> list[dict]:
        catalogue = self.plugin.catalogue_of(self.name)
        approved = self.plugin.approved_of(self.name).get(kind) or {}
        out = []
        for item in catalogue.get(kind) or []:
            key, value = upstream.digest_of(item, kind)
            if approved.get(key) == value and not (kind == "tools" and upstream.header_params(item)[1]):
                out.append(item)
        return out

    def tools(self) -> list[dict]:
        return self._approved("tools")

    def prompts(self) -> list[dict]:
        return self._approved("prompts")

    def resources(self) -> list[dict]:
        return self._approved("resources")

    def digest(self, kind: str, name: str) -> str:
        kinds = {"tool": "tools", "prompt": "prompts", "resource": "resources"}
        k = kinds.get(kind, kind)
        for item in self.plugin.catalogue_of(self.name).get(k) or []:
            if item.get("uri" if k == "resources" else "name") == name:
                return upstream.digest_of(item, k)[1]
        return ""

    def call(self, tool: str, arguments, gone=None) -> dict:
        guard = self.plugin.guard_call(self.name, tool, arguments)
        if guard:
            raise PermissionError(guard)
        running = self.plugin.running_for(self.name)  # (its live list looked at first, at its first call)
        definition = next((t for t in self.tools() if t["name"] == tool), None)
        if definition is None:
            raise LookupError(f"{tool} of {self.name} changed since you approved it, or is gone: nothing was done. "
                              "Approve it again on the Tools tab")
        extra = upstream.param_headers(definition, arguments) if running.client.era == "modern" else {}
        return running.client.ask("tools/call", {"name": tool, "arguments": dict(arguments)},
                                  timeout=upstream.CALL_S, gone=gone, name=tool, extra=extra)

    def read(self, uri: str) -> dict:
        running = self.plugin.running_for(self.name)
        return running.client.ask("resources/read", {"uri": uri}, name=uri)

    def get_prompt(self, name: str, arguments) -> dict:
        running = self.plugin.running_for(self.name)
        return running.client.ask("prompts/get", {"name": name, "arguments": dict(arguments)}, name=name)


def environment_of(system: str, env: Mapping[str, str], secrets: Mapping[str, str]) -> dict[str, str]:
    """A command's clean environment: only what a program needs to run (KEEP_WINDOWS or KEEP_LINUX, from this
    process's), then its own secrets. Never an agent's token, never a pair of Liminal's."""
    keep = KEEP_WINDOWS if system == "windows" else KEEP_LINUX
    fold = system == "windows"
    out = {}
    for want in keep:
        for name, value in env.items():
            if (name.upper() == want.upper()) if fold else name == want:
                out[want] = str(value)
                break
    out.update(secrets)
    return out


def launch_of(system: str, env: Mapping[str, str], d: Mapping, secrets: Mapping[str, str]) -> Launch:
    given = {k: v for k, v in secrets.items() if not d["secrets"].get(k)}
    variables = {**dict(d.get("env") or {}), **given}
    return Launch(tuple(d["argv"]), env=environment_of(system, env, variables), cwd=d.get("folder") or "",
                  drop=("*",), secret=tuple(given))


class Starter:
    """How a command's child is made and a held server's client opened: children.Piped by default; a test's stand-in
    in its place."""

    def __init__(self, piped=None):
        self.piped = piped or children.Piped
        self.lock = threading.Lock()

    def stdio(self, name: str, launch: Launch, home: Path, system: str) -> tuple[upstream.StdioLink, object]:
        link = upstream.StdioLink(name)
        child = self.piped(name, launch, home / "logs" / f"{name}.log", home / "run" / f"{name}.pid",
                           line=link.heard, ended=link.ended, system=system)
        link.child = child
        child.start()
        return link, child
