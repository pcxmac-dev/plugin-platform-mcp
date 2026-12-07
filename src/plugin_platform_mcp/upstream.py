"""The servers' side: the gateway as an MCP client of each server it holds.

Two links carry the messages:

- `StdioLink`: a local server, run as the plugin's own windowless child through pipes (liminal-libs' children.Piped:
  in a job object on Windows, a session of its own on Linux, its errors in its log, a line longer than its bound
  ending it). Each message is one line. A server's own request is answered only when it is ping; any other is refused
  (-32601), so no sampling, roots or elicitation reaches it.
- `HttpLink`: a server by its address (Streamable HTTP). Its name is resolved once for each connection and every
  address it resolves to is checked (servers.address_problem); the connection is pinned to the checked address, its
  Host and TLS name kept, against DNS rebinding. No proxy is used and no redirect followed. A JSON answer and an
  event stream's answer are both read. Its session (Mcp-Session-Id) is kept, and a 404 opens a new one once. A 401
  that names its resource metadata is said, and that address is never fetched. Toward a modern server a tool's
  x-mcp-header values go as Mcp-Param-* headers, encoded as the specification says.

`Client` speaks the server's protocol, as its definition says: "legacy" initializes (2025-11-25, accepting 2025-06-18
back), "modern" speaks 2026-07-28 with each request's _meta, "auto" asks server/discover first and initializes when
that is not a modern answer (a modern refusal, UnsupportedProtocolVersion, is not fallen back from). It declares no
sampling, roots or elicitation. It pages each list within its bounds: MAX_ITEMS of each kind, DEF_MOST bytes for a
definition and CATALOGUE_MOST for a server's whole catalogue. An upstream's instructions are dropped: only the
gateway's own reach an agent."""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
from collections.abc import Mapping
from typing import Callable

from . import __version__
from . import revisions as rv

MAX_ITEMS = 256  # tools, prompts and resources of one server, each, at most
DEF_MOST = 64 << 10  # bytes of one definition at most
CATALOGUE_MOST = 1 << 20  # bytes of a server's whole catalogue at most
PAGES_MOST = 64  # pages of one list at most
ANSWER_MOST = 4 << 20  # bytes of one answer read at most
CALL_S = 600.0  # what a call is given at most (the agent's hold, then its run)
START_S = 30.0  # what a server is given to answer its handshake
# what it tells a server of itself: the package's own release, never a second copy written by hand (O17, the T43
# verify3's item 3: put back to 0.1.1, nothing failed)
CLIENT_INFO = {"name": "liminal-platform-mcp", "version": __version__}
TOOL_FIELDS = ("name", "title", "description", "inputSchema", "outputSchema", "annotations")
PROMPT_FIELDS = ("name", "title", "description", "arguments")
RESOURCE_FIELDS = ("uri", "name", "title", "description", "mimeType")
FIELDS = {"tools": TOOL_FIELDS, "prompts": PROMPT_FIELDS, "resources": RESOURCE_FIELDS}
HEADER_TYPES = ("string", "integer", "boolean")  # what x-mcp-header may mark (never number)
HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,64}$")
METADATA = re.compile(r'resource_metadata="([^"]{1,500})"')


class UpstreamError(RuntimeError):
    """What a server did, or did not do, in words."""


def canonical(item: Mapping, fields) -> str:
    """A definition's canonical JSON: its named fields alone, keys sorted, no space."""
    picked = {k: item[k] for k in fields if k in item}
    return json.dumps(picked, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_of(item: Mapping, kind: str) -> tuple[str, str]:
    """(16 hex of the sha256 of its name, 24 hex of the sha256 of its canonical definition): what an approval keeps."""
    key = "uri" if kind == "resources" else "name"
    name = str(item.get(key, ""))
    return (hashlib.sha256(name.encode("utf-8")).hexdigest()[:16],
            hashlib.sha256(canonical(item, FIELDS[kind]).encode("utf-8")).hexdigest()[:24])


def header_params(tool: Mapping) -> tuple[dict[str, list[str]], str]:
    """A tool's x-mcp-header marks: {header name: the path of its parameter}, and "" or why the tool is left out (a
    mark that breaks the specification's rules: not a primitive of HEADER_TYPES, not reached through properties alone,
    a bad or repeated name)."""
    out: dict[str, list[str]] = {}
    problem = ""

    def walk(schema, path: list[str], plain: bool) -> None:
        nonlocal problem
        if not isinstance(schema, Mapping):
            return
        mark = schema.get(rv.X_MCP_HEADER)
        if mark is not None:
            if not plain:
                problem = problem or "a header parameter is not reached through properties alone"
            elif not isinstance(mark, str) or not HEADER_NAME.fullmatch(mark):
                problem = problem or "a header parameter's name is not one a header can have"
            elif schema.get("type") not in HEADER_TYPES:
                problem = problem or "a header parameter is not a string, an integer or a boolean"
            elif mark.lower() in (k.lower() for k in out):
                problem = problem or "two parameters name the same header"
            else:
                out[mark] = list(path)
        for key, value in schema.items():
            if key == "properties" and isinstance(value, Mapping):
                for name, sub in value.items():
                    walk(sub, [*path, str(name)], plain)
            elif key != rv.X_MCP_HEADER and isinstance(value, Mapping):
                walk(value, path, False)
            elif isinstance(value, list):
                for sub in value:
                    walk(sub, path, False)

    walk(tool.get("inputSchema") or {}, [], True)
    return out, problem


def param_headers(tool: Mapping, arguments: Mapping) -> dict[str, str]:
    """A call's Mcp-Param-* headers, from the values its tool's marks name (encoded where they must be)."""
    marks, problem = header_params(tool)
    if problem:
        return {}
    out = {}
    for name, path in marks.items():
        value = arguments
        for part in path:
            value = value.get(part) if isinstance(value, Mapping) else None
        if value is None:
            continue
        text = ("true" if value else "false") if isinstance(value, bool) else str(value)
        out[f"Mcp-Param-{name}"] = rv.header_of(text)
    return out


# -- the stdio link ----------------------------------------------------------------------------------------------------
class _Pending:
    def __init__(self):
        self.event = threading.Event()
        self.answer: dict | None = None


class StdioLink:
    """A local server through its pipes: `child` is a started children.Piped (or a test's stand-in with the same
    send, alive and stop), whose lines are handed to `heard` (this link's), and whose end to `ended`."""

    def __init__(self, name: str):
        self.name = name
        self.child = None
        self._lock = threading.Lock()
        self._waiting: dict[str, _Pending] = {}
        self._next = 0
        self.gone = ""  # why it ended ("" while it runs)

    def heard(self, line: str) -> None:
        """One line of the server's: an answer to one of ours, a request of its own (ping answered, the rest
        refused), or a notification (dropped)."""
        try:
            message = json.loads(line)
        except ValueError:
            return  # not JSON: what a server prints to its output by mistake is dropped
        if not isinstance(message, Mapping):
            return
        if "method" in message and "id" in message:
            if message.get("method") == "ping":
                self._send({"jsonrpc": "2.0", "id": message["id"], "result": {}})
            else:
                self._send(rv.error(rv.METHOD_NOT_FOUND, "the gateway answers no request but ping",
                                    rid=message["id"]))
            return
        if "id" in message:
            with self._lock:
                pending = self._waiting.pop(json.dumps(message["id"]), None)
            if pending is not None:
                pending.answer = dict(message)
                pending.event.set()

    def ended(self, why: str) -> None:
        self.gone = why or "it ended"
        with self._lock:
            waiting, self._waiting = list(self._waiting.values()), {}
        for pending in waiting:
            pending.event.set()

    def _send(self, message: Mapping) -> None:
        if self.child is None:
            raise UpstreamError(f"{self.name} does not run")
        try:
            self.child.send(json.dumps(message, separators=(",", ":"), ensure_ascii=False))
        except Exception as e:  # noqa: BLE001 - a child that does not take a line: said
            raise UpstreamError(f"{self.name} did not take the message: {e}") from None

    def request(self, message: dict, timeout: float, gone: Callable[[], bool] | None = None,
                headers: Mapping | None = None) -> dict:  # noqa: ARG002 - stdio has no header layer
        with self._lock:
            self._next += 1
            rid = message.setdefault("id", f"g{self._next}")
            pending = self._waiting[json.dumps(rid)] = _Pending()
        try:
            self._send(message)
        except UpstreamError:
            with self._lock:
                self._waiting.pop(json.dumps(rid), None)
            raise
        until = time.monotonic() + timeout
        while not pending.event.wait(min(0.5, max(0.0, until - time.monotonic()))):
            if gone is not None and gone():
                self.cancel(rid, "its agent closed its request")
                raise UpstreamError("dropped: its agent closed its request")
            if time.monotonic() >= until:
                self.cancel(rid, "it took too long")
                raise UpstreamError(f"{self.name} did not answer within {timeout:g} s")
        if pending.answer is None:
            raise UpstreamError(f"{self.name} ended before it answered ({self.gone or 'it ended'})")
        return pending.answer

    def notify(self, message: dict) -> None:
        self._send(message)

    def cancel(self, rid, reason: str) -> None:
        with self._lock:
            self._waiting.pop(json.dumps(rid), None)
        try:
            self._send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                        "params": {"requestId": rid, "reason": reason}})
        except UpstreamError:
            pass

    def close(self) -> None:
        pass


# -- the HTTP link -----------------------------------------------------------------------------------------------------
def pinned_transport(method: str, url: str, headers: Mapping[str, str], body: bytes | None, address: str,
                     timeout: float) -> tuple[int, dict[str, str], bytes]:
    """One HTTP request to `url` sent to the checked `address` alone (its Host and TLS name kept as the URL's), with no
    proxy and no redirect: (status, headers in lowercase, at most ANSWER_MOST bytes of the body)."""
    parts = urllib.parse.urlsplit(url)
    tls = parts.scheme == "https"
    port = parts.port or (443 if tls else 80)
    host = parts.hostname or ""

    class Pinned(http.client.HTTPSConnection if tls else http.client.HTTPConnection):
        def connect(self):
            raw = socket.create_connection((address, port), timeout)
            if tls:
                self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            else:
                self.sock = raw

    conn = Pinned(host, port, timeout=timeout)
    try:
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        conn.request(method, path, body=body, headers=dict(headers))
        reply = conn.getresponse()
        data = reply.read(ANSWER_MOST + 1)
        return reply.status, {k.lower(): v for k, v in reply.getheaders()}, data
    finally:
        conn.close()


def resolve(host: str, port: int) -> list[str]:
    """Every address a name resolves to, once."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(f[4][0]) for f in found))


def _events(text: str) -> list[dict]:
    """The JSON messages of an event stream's data lines."""
    out, data = [], []
    for line in [*text.splitlines(), ""]:
        if not line:
            if data:
                try:
                    out.append(json.loads("\n".join(data)))
                except ValueError:
                    pass
                data = []
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    return [m for m in out if isinstance(m, Mapping)]


class HttpLink:
    """A server by its address. `transport` and `resolver` stand in for pinned_transport and resolve; `check(address)`
    is "" or why an address it resolved to is refused; `headers()` its static headers (its secrets', never an agent's
    token)."""

    def __init__(self, name: str, url: str, *, check: Callable[[str], str], headers: Callable[[], Mapping[str, str]],
                 transport=None, resolver=None):
        self.name, self.url = name, url
        self.check, self.static = check, headers
        self.transport = transport or pinned_transport
        self.resolver = resolver or resolve
        self.session = ""
        self.version = ""
        self.reopen: Callable[[], None] | None = None  # the client's handshake, asked once after a 404
        self._next = 0
        self._lock = threading.Lock()

    def _address(self) -> str:
        parts = urllib.parse.urlsplit(self.url)
        host = parts.hostname or ""
        try:
            ipaddress.ip_address(host)
            found = [host]
        except ValueError:
            try:
                found = self.resolver(host, parts.port or (443 if parts.scheme == "https" else 80))
            except OSError as e:
                raise UpstreamError(f"{self.name}'s address {host} could not be resolved: {e}") from None
        if not found:
            raise UpstreamError(f"{self.name}'s address {host} resolves to nothing")
        for address in found:
            why = self.check(address)
            if why:
                raise UpstreamError(f"{self.name}'s address {host} resolves to {address}: {why}")
        return found[0]

    def _post(self, message: Mapping, extra: Mapping[str, str], timeout: float) -> tuple[int, dict, bytes]:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   **dict(self.static()), **dict(extra)}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.version and "MCP-Protocol-Version" not in headers:
            headers["MCP-Protocol-Version"] = self.version
        body = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return self.transport("POST", self.url, headers, body, self._address(), timeout)

    def request(self, message: dict, timeout: float, gone=None, headers: Mapping | None = None,
                again: bool = True) -> dict:  # noqa: ARG002 - closing the request is how HTTP cancels
        with self._lock:
            self._next += 1
            message.setdefault("id", f"g{self._next}")
        status, heard, data = self._post(message, headers or {}, timeout)
        if status == 404 and self.session and again and self.reopen is not None:
            self.session = ""
            self.reopen()
            return self.request(message, timeout, gone, headers, again=False)
        return self._read(message, status, heard, data)

    def _read(self, message: Mapping, status: int, heard: Mapping[str, str], data: bytes) -> dict:
        if 300 <= status < 400:
            raise UpstreamError(f"{self.name} answered {status}, a redirect: it is not followed")
        if status == 401:
            found = METADATA.search(heard.get("www-authenticate", ""))
            said = f" (it names its resource metadata at {found.group(1)}, which is not fetched)" if found else ""
            raise UpstreamError(f"{self.name} asks to be signed in with OAuth{said}: this version holds no OAuth")
        if len(data) > ANSWER_MOST:
            raise UpstreamError(f"{self.name}'s answer is more than {ANSWER_MOST >> 20} MiB")
        if heard.get("mcp-session-id") and message.get("method") == "initialize":
            self.session = heard["mcp-session-id"][:200]
        kind = heard.get("content-type", "").split(";")[0].strip().lower()
        text = data.decode("utf-8", "replace")
        if kind == "text/event-stream":
            found = [m for m in _events(text) if m.get("id") == message.get("id") and ("result" in m or "error" in m)]
            if not found:
                raise UpstreamError(f"{self.name}'s stream ended without its answer")
            return dict(found[-1])
        try:
            answer = json.loads(text)
        except ValueError:
            raise UpstreamError(f"{self.name} answered {status} without JSON") from None
        if not isinstance(answer, Mapping):
            raise UpstreamError(f"{self.name} answered {status} with no message")
        return dict(answer)

    def notify(self, message: dict) -> None:
        status, heard, data = self._post(message, {}, START_S)
        if status >= 400 and status != 405:
            raise UpstreamError(f"{self.name} refused a notification ({status})")

    def close(self) -> None:
        if not self.session:
            return
        headers = {**dict(self.static()), "Mcp-Session-Id": self.session}
        try:
            self.transport("DELETE", self.url, headers, None, self._address(), 5.0)
        except Exception:  # noqa: BLE001 - a session it does not end itself ends idle
            pass
        self.session = ""


# -- the client --------------------------------------------------------------------------------------------------------
class Client:
    """One server's MCP, over its link, in its protocol ("legacy", "auto", or "modern": 2026-07-28)."""

    def __init__(self, name: str, link, protocol: str = "legacy"):
        # (a definition names the modern era by its revision, 2026-07-28)
        self.name, self.link = name, link
        self.protocol = "modern" if protocol in rv.MODERN else protocol
        self.era = ""  # "legacy" or "modern", once opened
        self.version = ""

    def open(self, timeout: float = START_S) -> None:
        if self.protocol in ("modern", "auto"):
            try:
                answer = self.link.request(self._modern({"jsonrpc": "2.0", "method": "server/discover",
                                                         "params": {}}), timeout,
                                           headers=self._headers("server/discover"))
            except UpstreamError:
                if self.protocol == "modern":
                    raise
                answer = None
            if answer is not None and "result" in answer:
                versions = answer["result"].get("supportedVersions") if isinstance(answer["result"],
                                                                                   Mapping) else None
                if isinstance(versions, list) and rv.MODERN[0] in versions:
                    self.era, self.version = "modern", rv.MODERN[0]
                    return
            if answer is not None and isinstance(answer.get("error"), Mapping):
                if answer["error"].get("code") == rv.UNSUPPORTED_VERSION:
                    raise UpstreamError(f"{self.name} speaks none of the revisions asked (its answer: "
                                        f"{str(answer['error'].get('data'))[:200]})")
            if self.protocol == "modern":
                raise UpstreamError(f"{self.name} does not speak {rv.MODERN[0]}")
        self._initialize(timeout)

    def _initialize(self, timeout: float) -> None:
        answer = self.link.request({"jsonrpc": "2.0", "method": "initialize", "params": {
            "protocolVersion": rv.NEWEST_LEGACY, "capabilities": {}, "clientInfo": dict(CLIENT_INFO)}}, timeout)
        result = answer.get("result")
        if not isinstance(result, Mapping):
            raise UpstreamError(f"{self.name} refused to initialize: {_said(answer)}")
        version = result.get("protocolVersion")
        if version not in rv.LEGACY:
            raise UpstreamError(f"{self.name} speaks {str(version)[:20]}, none of {', '.join(rv.LEGACY)}")
        self.era, self.version = "legacy", version
        if isinstance(self.link, HttpLink):
            self.link.version = version
            self.link.reopen = lambda: self._initialize(timeout)
        self.link.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _modern(self, message: dict) -> dict:
        params = message.setdefault("params", {})
        meta = dict(params.get("_meta") or {})
        meta.update({rv.META_VERSION: rv.MODERN[0], rv.META_CAPABILITIES: {}, rv.META_CLIENT: dict(CLIENT_INFO)})
        params["_meta"] = meta
        return message

    def _headers(self, method: str, name: str = "") -> dict:
        if not isinstance(self.link, HttpLink):
            return {}
        out = {"MCP-Protocol-Version": rv.MODERN[0], "Mcp-Method": method}
        if name:
            out["Mcp-Name"] = rv.header_of(name)
        return out

    def ask(self, method: str, params: Mapping | None = None, *, timeout: float = START_S, gone=None,
            name: str = "", extra: Mapping | None = None) -> dict:
        """One request's result: UpstreamError for an error answer, in its words."""
        if not self.era:
            self.open()
        message = {"jsonrpc": "2.0", "method": method, "params": dict(params or {})}
        headers = {}
        if self.era == "modern":
            self._modern(message)
            headers = {**self._headers(method, name), **dict(extra or {})}
        answer = self.link.request(message, timeout, gone, headers=headers)
        if isinstance(answer.get("error"), Mapping):
            raise UpstreamError(f"{self.name}: {_said(answer)}")
        result = answer.get("result")
        if not isinstance(result, Mapping):
            raise UpstreamError(f"{self.name} answered no result")
        if self.era == "modern" and result.get("resultType", "complete") != "complete":
            raise UpstreamError(f"{self.name} asked for more input ({str(result.get('resultType'))[:40]}), which the "
                                "gateway does not relay")
        return dict(result)

    def catalogue(self) -> dict:
        """Its tools, prompts and resources, each list paged within the bounds, each definition at most DEF_MOST and
        all of them at most CATALOGUE_MOST: {"tools", "prompts", "resources", "left"}, "left" saying what was left
        out, in words."""
        out: dict = {"tools": [], "prompts": [], "resources": [], "left": []}
        total = 0
        for kind, method in (("tools", "tools/list"), ("prompts", "prompts/list"), ("resources", "resources/list")):
            cursor, pages = None, 0
            while pages < PAGES_MOST:
                pages += 1
                try:
                    result = self.ask(method, {"cursor": cursor} if cursor else {})
                except UpstreamError as e:
                    if kind != "tools" and "-32601" in str(e):
                        break  # a server that offers no prompts, or no resources
                    raise
                for item in result.get(kind) or []:
                    if not isinstance(item, Mapping):
                        continue
                    size = len(json.dumps(item, ensure_ascii=False, default=str).encode("utf-8"))
                    if size > DEF_MOST:
                        out["left"].append(f"a {kind[:-1]} of more than {DEF_MOST >> 10} KiB")
                        continue
                    if len(out[kind]) >= MAX_ITEMS:
                        out["left"].append(f"{kind} past {MAX_ITEMS}")
                        break
                    if total + size > CATALOGUE_MOST:
                        out["left"].append(f"what is past {CATALOGUE_MOST >> 20} MiB")
                        break
                    total += size
                    out[kind].append(dict(item))
                cursor = result.get("nextCursor")
                if not isinstance(cursor, str) or not cursor:
                    break
        out["left"] = list(dict.fromkeys(out["left"]))
        return out

    def close(self) -> None:
        try:
            self.link.close()
        finally:
            self.era = ""


def _said(answer: Mapping) -> str:
    err = answer.get("error")
    if isinstance(err, Mapping):
        return f"{str(err.get('message', ''))[:300]} ({err.get('code')})"
    return "no answer it could read"
