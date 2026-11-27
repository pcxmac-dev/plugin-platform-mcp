"""The servers it holds, as the plugin works with them: read through the login once, at attach, and used from memory;
added, changed and removed from its page; started only when an allowed call (or Look at its tools…) needs one; stopped
after IDLE_S unused, by Stop, at detach and when the platform stops.

What a server offers is its catalogue as last looked at (home/servers/<s>/catalog.json), shown to agents only where
the user approved each definition by its digest. When a server starts, its live list is looked at again before its
first call: a definition that changed is hidden until it is approved again, and the call is refused in words."""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Mapping
from pathlib import Path

from liminal_libs import instances, ports
from liminal_libs.machines.ai import Refusal, exactly
from liminal_libs.machines.modelserver import RELAYS

from . import catalogue as pinned
from . import servers as sv
from . import upstream

CATALOG = "catalog.json"
CATALOG_READ_MOST = 2 * upstream.CATALOGUE_MOST
REAP_EVERY_S = 30.0
FLAG_WORDS = ("ignore previous", "ignore all previous", "disregard", "you must", "do not tell", "don't tell",
              "system prompt", "<important>", "before using this tool", "instead of the user", "secretly")


def flags_of(item: Mapping) -> list[str]:
    """What in a definition reads like instructions to the model, or hides what it says: in words."""
    from liminal_libs.machines.protocol import visible
    import re

    text = json.dumps(item, ensure_ascii=False)
    words = " ".join(str(item.get(k) or "") for k in ("name", "title", "description"))  # what the model reads as prose
    for prop in ((item.get("inputSchema") or {}).get("properties") or {}).values():
        if isinstance(prop, Mapping):
            words += " " + str(prop.get("description") or "")
    lower = words.lower()
    out = [f"it says {w!r}" for w in FLAG_WORDS if w in lower]
    if visible(text) != text:
        out.append("it holds characters that draw nothing or turn the text's direction")
    if re.search(r"[A-Za-z0-9+/]{120,}={0,2}", words):
        out.append("it holds a long Base64 run")
    if re.search(r"[a-z][a-z0-9+.-]*://", lower):
        out.append("it names an address")
    return out


class _Start:
    """A server's start under way: the generation it began in, set once it is made or failed, and its error."""

    def __init__(self, generation: int):
        self.generation = generation
        self.done = threading.Event()
        self.error: BaseException | None = None


class Holder:
    """The servers of one plugin."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.lock = threading.RLock()
        self.defs: dict[str, dict] = {}
        self.approved: dict[str, dict] = {}
        self.secrets: dict[str, dict[str, str]] = {}
        self.catalogues: dict[str, dict] = {}
        self.texts: dict[str, str] = {}
        self.running: dict[str, sv.Running] = {}
        self.starting: dict[str, _Start] = {}  # a start under way, outside the lock (0.1.1): its callers wait on it
        self.generation: dict[str, int] = {}  # each server's, moved on by a stop: a start begun before is not kept
        self.problem = ""
        self.starter = sv.Starter()
        self.transport = None  # upstream.pinned_transport unless a test gives another
        self.resolver = None  # upstream.resolve unless a test gives another
        self.auto_reap = True
        self._reaper: threading.Thread | None = None
        self._wake = threading.Event()

    # -- the pairs ----------------------------------------------------------------------------------------------------
    def v(self, what: str) -> str:
        return self.plugin.variable(what)

    def load(self) -> None:
        """What is kept, read through the login now, once: then used from memory."""
        problems: list[str] = []
        with self.lock:
            self.defs, self.approved, self.secrets, self.texts = {}, {}, {}, {}
            text = self._read(self.v("servers"), problems)
            names = []
            try:
                raw = json.loads(text) if text else {}
                names = [n for n in (raw.get("servers") or []) if isinstance(n, str) and sv.NAME.fullmatch(n)]
            except (ValueError, AttributeError):
                problems.append("what is kept of its servers is not readable: none is used until one is added again")
            for name in names[:sv.MAX_SERVERS]:
                d = sv.definition_of(self._read(self.v(f"server_{name}"), problems))
                if d is None:
                    problems.append(f"{name}'s definition could not be read: it is left out")
                    continue
                self.defs[name] = d
                self.approved[name] = self._approved_of(self._read(self.v(f"server_{name}_approved"), problems))
                self.secrets[name] = {}
                for secret in d["secrets"]:
                    value = self._read(self.v(f"server_{name}_secret_{secret}"), problems)
                    if value:
                        self.plugin.remember_secret(value)
                        self.secrets[name][secret] = value
                self.catalogues[name] = self._catalogue_file(name)
            self.problem = "; ".join(problems)

    def _read(self, variable: str, problems: list[str]) -> str:
        try:
            text = self.plugin.pair(variable) or ""
        except Exception as e:  # noqa: BLE001 - said, and nothing of it used
            problems.append(f"{variable} could not be read ({str(e)[:200]})")
            return ""
        if "_SECRET_" not in variable:
            self.texts[variable] = text
        return text

    def _keep(self, variable: str, text: str | None) -> str:
        where = self.plugin.keep_pair(variable, text)
        if "_SECRET_" not in variable:
            if text is None:
                self.texts.pop(variable, None)
            else:
                self.texts[variable] = text
        return where

    @staticmethod
    def _approved_of(text: str) -> dict:
        try:
            raw = json.loads(text) if text else {}
        except ValueError:
            return {}
        out = {}
        for kind in ("tools", "prompts", "resources"):
            got = raw.get(kind) if isinstance(raw, dict) else None
            if isinstance(got, dict):
                out[kind] = {k: v for k, v in list(got.items())[:sv.APPROVED_MOST] if isinstance(k, str)
                             and isinstance(v, str) and len(k) == 16 and len(v) == 24}
        return out

    def changed(self) -> list[str]:
        """The variables of its servers' pairs changed outside this plugin since it read or kept them last."""
        with self.lock:
            texts = dict(self.texts)
        if not texts:
            return []
        try:
            login = self.plugin._login()
            if not login.signed_in:
                return []
            now = login.variables(list(texts)) or {}
        except Exception:  # noqa: BLE001
            return []
        return [v for v, t in texts.items() if (now.get(v) or "") != (t or "")]

    def _keep_names(self) -> None:
        names = list(self.defs)
        self._keep(self.v("servers"), json.dumps({"v": 1, "servers": names}, separators=(",", ":")) if names
                   else None)

    # -- the catalogue's file ------------------------------------------------------------------------------------------
    def folder(self, name: str) -> Path:
        return self.plugin.home / "servers" / name

    def _catalogue_file(self, name: str) -> dict:
        path = self.folder(name) / CATALOG
        try:
            if path.stat().st_size > CATALOG_READ_MOST:
                return {}
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: [i for i in raw.get(k) or [] if isinstance(i, dict)][:upstream.MAX_ITEMS]
                for k in ("tools", "prompts", "resources")} | {"at": str(raw.get("at") or ""),
                                                                "left": list(raw.get("left") or [])}

    def _write_catalogue(self, name: str, found: dict) -> None:
        folder = self.folder(name)
        folder.mkdir(parents=True, exist_ok=True)
        whole = {"v": 1, "at": instances.now_iso(self.plugin.out.clock), **found}
        temp = folder / (CATALOG + ".new")
        temp.write_text(json.dumps(whole, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(folder / CATALOG)
        with self.lock:
            self.catalogues[name] = {k: whole.get(k) or [] for k in ("tools", "prompts", "resources")} | {
                "at": whole["at"], "left": whole.get("left") or []}

    # -- reads --------------------------------------------------------------------------------------------------------
    def names(self) -> list[str]:
        with self.lock:
            return sorted(self.defs)

    def definition(self, name: str) -> dict:
        with self.lock:
            d = self.defs.get(name)
        if d is None:
            raise LookupError(f"no MCP server {str(name)[:40]!r} is held here")
        return d

    def catalogue_of(self, name: str) -> dict:
        with self.lock:
            return dict(self.catalogues.get(name) or {})

    def approved_of(self, name: str) -> dict:
        with self.lock:
            return dict(self.approved.get(name) or {})

    def rows(self) -> list[dict]:
        """Each server as its table shows it: name, how, state, approved of listed, last used."""
        out = []
        for name in self.names():
            d = self.definition(name)
            cat, ok = self.catalogue_of(name), self.approved_of(name)
            listed = len(cat.get("tools") or [])
            approved = sum(1 for t in cat.get("tools") or []
                           if (ok.get("tools") or {}).get(upstream.digest_of(t, "tools")[0])
                           == upstream.digest_of(t, "tools")[1])
            with self.lock:
                running = self.running.get(name)
                starting = name in self.starting
            alive = running is not None and (running.child is None or getattr(running.child, "alive", True))
            state = "running" if alive else "starting" if starting else "stopped"
            out.append({"name": name, "how": sv.how_words(d), "kind": d["how"], "protocol": d["protocol"],
                        "state": state, "tools": f"{approved} of {listed}",
                        "looked": cat.get("at") or "never", "secrets": sorted(d["secrets"]),
                        "last": time.strftime("%H:%M:%S", time.localtime(running.last)) if running else ""})
        return out

    # -- the network checks --------------------------------------------------------------------------------------------
    def _table(self):
        probe = self.plugin.out.probe
        if probe is None:
            from liminal_libs import resources
            probe = resources.default_probe()
        try:
            return list(probe.connections()), probe
        except Exception:  # noqa: BLE001 - a table that cannot be read refuses nothing more
            return [], probe

    def relay_ports(self) -> set[int]:
        table, probe = self._table()
        by: dict[int, set[int]] = {}
        for c in table:
            if getattr(c, "state", "") != "listening":
                continue
            end = ports.endpoint(getattr(c, "local", ""))
            if end is not None:
                by.setdefault(int(getattr(c, "pid", 0) or 0), set()).add(end[1])
        try:
            names = dict(probe.program_names([p for p in by if p])) if by else {}
        except Exception:  # noqa: BLE001
            names = {}
        return {port for pid, held in by.items() if str(names.get(pid) or "").lower() in RELAYS for port in held}

    def own_addresses(self) -> set[str]:
        table, _ = self._table()
        out = set()
        for c in table:
            end = ports.endpoint(getattr(c, "local", ""))
            if end is not None and end[0] not in ("0.0.0.0", "::", "*", ""):
                out.add(end[0])
        return out

    # -- the page's changes -----------------------------------------------------------------------------------------
    def _room(self, name: str) -> None:
        with self.lock:
            if name in self.defs:
                raise Refusal(f"{name} is a server here already: remove it first, or change it")
            if len(self.defs) >= sv.MAX_SERVERS:
                raise Refusal(f"{sv.MAX_SERVERS} MCP servers at most: remove one first")

    def add_command(self, name, program, arguments="", folder="", protocol="legacy", accept_command=False) -> dict:
        server = sv.name_of(name)
        self._room(server)
        prog = str(program or "").strip()
        if not prog:
            raise Refusal("a command names its program")
        argv = [prog, *sv.split_arguments(arguments)]
        said = str(protocol or "legacy").strip()
        if said not in sv.PROTOCOLS:
            raise Refusal(f"its protocol is {', '.join(sv.PROTOCOLS)}, not {said[:20]!r}")
        where = str(folder or "").strip()
        if where and not Path(where).is_absolute():
            raise Refusal("its folder is a whole path")
        d = {"how": "command", "argv": argv, "folder": where, "protocol": said, "secrets": {}}
        text = sv.definition_text(d)
        if not exactly(accept_command):
            fetched = sv.launcher(argv)
            words = [f"{server} starts this command, exactly, whenever an allowed call needs it: {sv.RUNS_AS_YOU}.",
                     *sv.command_lines(argv)]
            if fetched:
                words.append(f"{fetched} fetches its code anew at each start, unchecked: a pinned server of the "
                             "Catalogue tab is checked by its sums")
            raise Refusal("\n".join(words), accept=sv.ACCEPT_COMMAND)
        with self.lock:
            self._room(server)
            self._keep(self.v(f"server_{server}"), text)
            self.defs[server] = d
            self.approved[server], self.secrets[server], self.catalogues[server] = {}, {}, {}
            self._keep_names()
        return {"said": f"{server} held: a command, {len(argv)} words", "ok": True,
                "lines": ["nothing of it is shown to an agent until you look at its tools and approve them, and "
                          "grant it"]}

    def hold_installed(self, server: str, entry, argv: list[str], env: dict, owner: str, repository: str,
                       folders: list[str]) -> None:
        """A server the Catalogue installed, held as a command (its install was its confirmation)."""
        d = {"how": "command", "argv": list(argv), "folder": "", "protocol": "legacy", "secrets": {},
             "entry": entry.id, "env": dict(env)}
        if owner:
            d["agent"] = owner
        if repository:
            d["repository"] = repository
        if folders:
            d["folders"] = list(folders)
        text = sv.definition_text(d)
        with self.lock:
            self._room(server)
            self._keep(self.v(f"server_{server}"), text)
            self.defs[server] = sv.definition_of(text)
            self.approved[server], self.secrets[server], self.catalogues[server] = {}, {}, {}
            self._keep_names()

    def add_address(self, name, address, protocol="legacy", accept_remote=False, accept_plain=False) -> dict:
        server = sv.name_of(name)
        self._room(server)
        url = str(address or "").strip()
        why, host, port, plain = sv.address_problem(url, self.relay_ports(), self.own_addresses())
        if why:
            raise Refusal(f"{url[:200]} is refused: {why}")
        said = str(protocol or "legacy").strip()
        if said not in sv.PROTOCOLS:
            raise Refusal(f"its protocol is {', '.join(sv.PROTOCOLS)}, not {said[:20]!r}")
        lan = sv.is_lan(host)
        d = {"how": "address", "url": url, "protocol": said, "secrets": {}, "lan": lan}
        text = sv.definition_text(d)
        if plain and not exactly(accept_plain):
            raise Refusal(f"{url} is plain http: what it is sent and answers can be read and changed on the way",
                          accept=sv.ACCEPT_PLAIN)
        if not exactly(accept_remote):
            where = "a machine of your network" if lan else "another machine"
            raise Refusal(f"{server} is reached at {url}, {where}: what agents you grant it send it goes there. Its "
                          "name is resolved at each connection and checked again", accept=sv.ACCEPT_REMOTE)
        with self.lock:
            self._room(server)
            self._keep(self.v(f"server_{server}"), text)
            self.defs[server] = d
            self.approved[server], self.secrets[server], self.catalogues[server] = {}, {}, {}
            self._keep_names()
        return {"said": f"{server} held: {url}", "ok": True, "lines": ["no OAuth is offered in this version"]}

    def change(self, name, protocol="", folder=None) -> dict:
        server = sv.name_of(name)
        d = dict(self.definition(server))
        said = str(protocol or "").strip()
        if said:
            if said not in sv.PROTOCOLS:
                raise Refusal(f"its protocol is {', '.join(sv.PROTOCOLS)}, not {said[:20]!r}")
            d["protocol"] = said
        if folder is not None and d["how"] == "command":
            where = str(folder).strip()
            if where and not Path(where).is_absolute():
                raise Refusal("its folder is a whole path")
            d["folder"] = where
        with self.lock:  # kept first, then stopped (0.1.1): a call in between never starts the old definition
            self._keep(self.v(f"server_{server}"), sv.definition_text(d))
            self.defs[server] = d
        self.stop(server)
        return {"said": f"{server} changed: {d['protocol']}", "ok": True}

    def remove(self, name) -> dict:
        server = sv.name_of(name)
        d = self.definition(server)
        with self.lock:  # forgotten first, then stopped (0.1.1): a call in between finds no server to start again
            for secret in d["secrets"]:
                self._keep(self.v(f"server_{server}_secret_{secret}"), None)
            self._keep(self.v(f"server_{server}_approved"), None)
            self._keep(self.v(f"server_{server}"), None)
            for kept in (self.defs, self.approved, self.secrets, self.catalogues):
                kept.pop(server, None)
            self._keep_names()
        self.stop(server)
        return {"said": f"{server} removed, with its secrets and what you approved of it", "ok": True,
                "lines": ["what agents were granted of it is no longer offered"]}

    def set_secret(self, name, secret, value, header="") -> dict:
        server = sv.name_of(name)
        d = dict(self.definition(server))
        key = str(secret or "").strip().upper()
        if not sv.SECRET.fullmatch(key):
            raise Refusal("a secret is named by 1 to 16 capital letters and digits")
        text = str(value if value is not None else "")
        if not text:
            raise Refusal("a secret has a value")
        to = str(header or "").strip()
        if to and not sv.HEADER.fullmatch(to):
            raise Refusal("a header is named by letters, digits and hyphens")
        if to and d["how"] != "address":
            raise Refusal("a command's secret goes into its environment, not a header")
        if key not in d["secrets"] and len(d["secrets"]) >= sv.SECRETS_MOST:
            raise Refusal(f"{sv.SECRETS_MOST} secrets of one server at most")
        d["secrets"] = {**d["secrets"], key: to}
        self.plugin.remember_secret(text)
        with self.lock:
            where = self._keep(self.v(f"server_{server}_secret_{key}"), text)
            self._keep(self.v(f"server_{server}"), sv.definition_text(d))
            self.defs[server] = d
            self.secrets.setdefault(server, {})[key] = text
        self.stop(server)
        target = f"the header {to}" if to else f"its environment, as {key}"
        return {"said": f"{server}'s secret {key} kept: it goes to {target}", "ok": True,
                "lines": [f"kept in {where}", "on Windows every program you run can read what is kept there"]}

    def forget_secret(self, name, secret) -> dict:
        server = sv.name_of(name)
        d = dict(self.definition(server))
        key = str(secret or "").strip().upper()
        if key not in d["secrets"]:
            raise Refusal(f"{server} has no secret {key[:16]!r}")
        d["secrets"] = {k: v for k, v in d["secrets"].items() if k != key}
        with self.lock:
            self._keep(self.v(f"server_{server}_secret_{key}"), None)
            self._keep(self.v(f"server_{server}"), sv.definition_text(d))
            self.defs[server] = d
            self.secrets.get(server, {}).pop(key, None)
        self.stop(server)
        return {"said": f"{server}'s secret {key} forgotten", "ok": True}

    def look(self, name) -> dict:
        """Its tools, prompts and resources listed now (it is started for that, and left to its idle stop): what is
        new or changed since it was approved, and what reads like instructions."""
        server = sv.name_of(name)
        running = self.running_for(server, check=False)
        found = running.client.catalogue()
        self._write_catalogue(server, found)
        ok = self.approved_of(server)
        lines, waiting = [], 0
        for kind in ("tools", "prompts", "resources"):
            for item in found[kind]:
                key, value = upstream.digest_of(item, kind)
                if (ok.get(kind) or {}).get(key) != value:
                    waiting += 1
                if kind == "tools":
                    _, bad = upstream.header_params(item)
                    if bad:
                        lines.append(f"{item.get('name')}: left out ({bad})")
                for flag in flags_of(item):
                    lines.append(f"{item.get('name') or item.get('uri')}: {flag}")
        lines += [f"left out: {w}" for w in found.get("left") or []]
        counts = ", ".join(f"{len(found[k])} {k}" for k in ("tools", "prompts", "resources"))
        return {"said": f"{server} lists {counts}; {waiting} not approved yet", "ok": True, "lines": lines,
                "waiting": waiting}

    def approve(self, name, accept=False) -> dict:
        """Every definition it listed last approved, by its digest (a flagged one asked a second time)."""
        server = sv.name_of(name)
        cat = self.catalogue_of(server)
        if not cat.get("at"):
            raise Refusal(f"{server}'s tools were never looked at: Look at its tools… first")
        flagged = [f"{i.get('name') or i.get('uri')}: {f}" for k in ("tools", "prompts", "resources")
                   for i in cat.get(k) or [] for f in flags_of(i)]
        if flagged and not exactly(accept):
            raise Refusal("Some of what it lists reads like instructions to the model, or hides what it says:\n"
                          + "\n".join(flagged[:20]), accept="accept")
        approved = {k: dict(upstream.digest_of(i, k) for i in cat.get(k) or []) for k in
                    ("tools", "prompts", "resources")}
        text = json.dumps(approved, separators=(",", ":"), sort_keys=True)
        with self.lock:
            where = self._keep(self.v(f"server_{server}_approved"), text)
            self.approved[server] = approved
        counts = ", ".join(f"{len(approved[k])} {k}" for k in approved)
        return {"said": f"{server}: {counts} approved, as they are now", "ok": True,
                "lines": [f"kept in {where}", "a definition that changes is hidden again until you approve it"]}

    # -- running ------------------------------------------------------------------------------------------------------
    def running_for(self, name: str, check: bool = True) -> sv.Running:
        """The server, running: started now when it is not (and, with `check`, its live list looked at against what
        was approved before its first call). The start runs outside the holder's lock (0.1.1; the review of item 14,
        P3-2): a server that does not answer its handshake holds up only its own callers, never the other servers,
        the agents' lists or the page. A second caller for a server that is starting waits for that start and shares
        what it made or how it failed."""
        server = sv.name_of(name)
        while True:
            with self.lock:
                running = self.running.get(server)
                if running is not None and running.child is not None and not getattr(running.child, "alive", True):
                    self.running.pop(server, None)
                    running = None
                if running is not None:
                    running.last = time.monotonic()
                    break
                start = self.starting.get(server)
                mine = start is None
                if mine:
                    start = self.starting[server] = _Start(self.generation.get(server, 0))
            if mine:
                running = self._made(server, start)
                break
            self._wait(start)
            if start.error is not None:
                raise start.error
        if check and not running.checked:
            found = running.client.catalogue()
            self._write_catalogue(server, found)
            running.checked = True
        return running

    def _made(self, server: str, start: "_Start") -> sv.Running:
        """A server started outside the lock, then kept under it, unless it was stopped, changed or removed while it
        started (its generation moved on, or its definition is gone): then it is ended, never left running, and its
        callers are told so."""
        try:
            made = self._start(server)
        except BaseException as e:
            with self.lock:
                if self.starting.get(server) is start:
                    self.starting.pop(server)
            start.error = e
            start.done.set()
            raise
        with self.lock:
            if self.starting.get(server) is start:
                self.starting.pop(server)
            kept = start.generation == self.generation.get(server, 0) and server in self.defs
            if kept:
                made.last = time.monotonic()
                self.running[server] = made
                self._start_reaper()
            else:
                start.error = upstream.UpstreamError(f"{server} was stopped, changed or removed while it started: it "
                                                     "was ended, not kept")
        start.done.set()
        if not kept:
            self._end(made)
            raise start.error
        return made

    def _start(self, server: str) -> sv.Running:
        d = self.definition(server)
        secrets = dict(self.secrets.get(server) or {})
        if d["how"] == "command":
            env = self.plugin.out.env if self.plugin.out.env is not None else __import__("os").environ
            repositories = [o.get("repository", "") for o in self.defs.values() if o.get("entry") == "git"]
            d = {**d, "argv": pinned.read_only_argv(d, repositories)}
            launch = sv.launch_of(self.plugin.system, env, d, secrets)
            try:
                link, child = self.starter.stdio(server, launch, self.plugin.home, self.plugin.system)
            except Exception as e:  # noqa: BLE001
                raise upstream.UpstreamError(self.plugin._scrubbed(f"{server} could not start: {e}")) from None
            client = upstream.Client(server, link, d["protocol"])
            try:
                client.open()
            except Exception:
                child.stop(sv.GRACE_S)
                raise
            return sv.Running(server, client, child)
        headers = {h: secrets[k] for k, h in d["secrets"].items() if h and k in secrets}
        relays, own = self.relay_ports(), self.own_addresses()
        link = upstream.HttpLink(server, d["url"], check=lambda a: sv.ip_problem(a, own),
                                 headers=lambda: headers, transport=self.transport, resolver=self.resolver)
        why, *_ = sv.address_problem(d["url"], relays, own)
        if why:
            raise upstream.UpstreamError(f"{server} is refused: {why}")
        client = upstream.Client(server, link, d["protocol"])
        client.open()
        return sv.Running(server, client)

    @staticmethod
    def _wait(start: "_Start") -> None:
        """A start under way waited for (its handshake is bounded by upstream.START_S)."""
        start.done.wait()

    @staticmethod
    def _end(running: sv.Running) -> None:
        """A server's client closed and its child stopped."""
        try:
            running.client.close()
        finally:
            if running.child is not None:
                running.child.stop(sv.GRACE_S)

    def stop(self, name) -> str:
        with self.lock:
            self.generation[name] = self.generation.get(name, 0) + 1  # a start under way is ended when it is made
            running = self.running.pop(name, None)
        if running is None:
            return f"{name} does not run"
        self._end(running)
        return f"{name} stopped"

    def stop_all(self) -> None:
        with self.lock:
            for name in list(self.starting):
                self.generation[name] = self.generation.get(name, 0) + 1
        for name in list(self.running):
            try:
                self.stop(name)
            except Exception:  # noqa: BLE001 - the rest are stopped all the same
                pass
        self._wake.set()

    def reap(self, now: float | None = None) -> list[str]:
        """Each server unused for IDLE_S stopped: their names. Each is found idle and taken out of `running` in one
        hold of the lock (0.1.1; the review of item 14, P3-3), so a call that takes a server is never handed one the
        reaper then ends: it gets the one it took, or a fresh start."""
        at = time.monotonic() if now is None else now
        with self.lock:
            idle = {n: r for n, r in self.running.items() if at - r.last >= sv.IDLE_S}
            for name in idle:
                self.running.pop(name)
                self.generation[name] = self.generation.get(name, 0) + 1
        for running in idle.values():
            try:
                self._end(running)
            except Exception:  # noqa: BLE001 - the rest are ended all the same
                pass
        return list(idle)

    def _start_reaper(self) -> None:
        if not self.auto_reap or (self._reaper is not None and self._reaper.is_alive()):
            return
        self._wake.clear()

        def loop():
            while not self._wake.wait(REAP_EVERY_S):
                self.reap()
                with self.lock:
                    if not self.running:
                        return

        self._reaper = threading.Thread(target=loop, daemon=True, name="mcp-reaper")
        self._reaper.start()

    def guard_call(self, server: str, tool: str, arguments) -> str:
        return pinned.guard(self.definition(server), tool, arguments)
