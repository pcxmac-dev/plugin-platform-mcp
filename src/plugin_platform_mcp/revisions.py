"""MCP's revisions as the gateway speaks them (pure: nothing is reached, nothing is kept).

Two eras (MCP 2026-07-28's versioning page; C-M1.2a to C-M1.2h of the checks made before the build):

- LEGACY, 2025-11-25 and 2025-06-18: initialize and notifications/initialized open a session (Mcp-Session-Id), each
  later request names the session's revision (MCP-Protocol-Version), and ping is answered. Every harness the plugins
  wire asks for one of these by default (OpenCode, Pi and cn 2025-11-25; Codex 2025-06-18). An older revision asked
  for is answered with 2025-11-25: 2025-03-26 is not kept, since no harness of the platform's asks for it.
- MODERN, 2026-07-28: no initialize and no session. Each request names its revision and the client's capabilities in
  its own _meta; server/discover says what the server speaks; Mcp-Method, and Mcp-Name for a call, a read and a
  prompt, go with each request and must match its body (HeaderMismatch, -32020); every result says its resultType,
  and lists and reads say how long they may be cached (ttlMs) and for whom (cacheScope). ping is gone.

What is not offered in either era: logging/setLevel, completion/complete, subscriptions/listen and the Tasks
extension; resources/templates/list answers an empty list; no sampling, roots or elicitation is asked of an agent."""
from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Mapping

LEGACY = ("2025-11-25", "2025-06-18")  # newest first: the first is what an unknown legacy ask is answered with
MODERN = ("2026-07-28",)
ALL = (*MODERN, *LEGACY)  # every revision the gateway speaks, newest first
NEWEST_LEGACY = LEGACY[0]

# the methods each era serves (an agent's requests and notifications)
LEGACY_METHODS = ("initialize", "ping", "tools/list", "tools/call", "resources/list", "resources/read",
                  "resources/templates/list", "prompts/list", "prompts/get")
MODERN_METHODS = ("server/discover", "tools/list", "tools/call", "resources/list", "resources/read",
                  "resources/templates/list", "prompts/list", "prompts/get")
NOTIFICATIONS = ("notifications/initialized", "notifications/cancelled")
NAMED = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}  # what Mcp-Name repeats (2026-07-28)
CACHED = ("server/discover", "tools/list", "prompts/list", "resources/list", "resources/templates/list",
          "resources/read")  # the results that carry ttlMs and cacheScope (2026-07-28)

# JSON-RPC's codes, and the specification's own (2026-07-28: -32020 to -32099 are the specification's)
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
HEADER_MISMATCH = -32020
MISSING_CAPABILITY = -32021
UNSUPPORTED_VERSION = -32022

# the headers, named in lowercase as the route hands them over
SESSION = "mcp-session-id"
VERSION = "mcp-protocol-version"
METHOD = "mcp-method"
NAME = "mcp-name"
PARAM = "mcp-param-"  # a tool's own headers (x-mcp-header): passed on by the route and ignored here
LAST_EVENT = "last-event-id"
X_MCP_HEADER = "x-mcp-header"  # what marks a tool's parameter as a header: stripped from what the gateway lists

META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
META_CLIENT = "io.modelcontextprotocol/clientInfo"
META_SERVER = "io.modelcontextprotocol/serverInfo"

TTL_MS = 60_000  # how long a list or a read may be kept by the agent
SCOPE = "private"  # lists differ by agent, so never "public"

SENTINEL = re.compile(r"^=\?base64\?([A-Za-z0-9+/]*={0,2})\?=$")  # a header's value as Base64 of its UTF-8 bytes
PLAIN = re.compile(r"^[\x21-\x7e](?:[\x20-\x7e]*[\x21-\x7e])?$")  # visible ASCII, no space at either end


class HeaderError(ValueError):
    """A header that cannot be read as the specification writes it (HeaderMismatch)."""


def legacy_answer(asked) -> str:
    """The revision an initialize is answered with: the one asked for when it is one of LEGACY, else the newest."""
    return asked if isinstance(asked, str) and asked in LEGACY else NEWEST_LEGACY


def header_value(text) -> str:
    """A header's value as it is meant: the =?base64?...?= form decoded (its UTF-8 bytes), any other value as it is.
    HeaderError for a Base64 form that does not decode, and for a value that holds what no header may (a control
    character, or a character past ASCII, unencoded)."""
    said = "" if text is None else str(text)
    found = SENTINEL.fullmatch(said)
    if found:
        try:
            return base64.b64decode(found.group(1), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            raise HeaderError("a header's Base64 form does not decode to UTF-8 text") from None
    if said and not PLAIN.fullmatch(said):
        raise HeaderError("a header's value holds a character no header may hold unencoded")
    return said


def header_of(value: str) -> str:
    """A value as a header carries it (the client's side): as it is when it is plain visible ASCII and does not look
    like the Base64 form itself, else that form."""
    text = str(value)
    if PLAIN.fullmatch(text) and not text.startswith("=?base64?"):
        return text
    return "=?base64?" + base64.b64encode(text.encode("utf-8")).decode("ascii") + "?="


def meta_of(body) -> Mapping:
    """A request's params._meta, or an empty one."""
    params = body.get("params") if isinstance(body, Mapping) else None
    meta = params.get("_meta") if isinstance(params, Mapping) else None
    return meta if isinstance(meta, Mapping) else {}


def era_of(body, headers: Mapping[str, str]) -> str:
    """"modern" or "legacy", from a request's first words: an initialize is legacy; a request whose _meta names a
    revision, a server/discover, and one whose MCP-Protocol-Version is a modern revision are modern; the rest is
    legacy (a session's)."""
    method = body.get("method") if isinstance(body, Mapping) else None
    if method == "initialize":
        return "legacy"
    if method == "server/discover" or META_VERSION in meta_of(body):
        return "modern"
    if headers.get(VERSION, "").strip() in MODERN:
        return "modern"
    return "legacy"


def strip_headers(schema):
    """A tool's schema without any x-mcp-header mark, at any depth (a copy): no conforming client then sends an
    Mcp-Param-* header to the gateway."""
    if isinstance(schema, Mapping):
        return {k: strip_headers(v) for k, v in schema.items() if k != X_MCP_HEADER}
    if isinstance(schema, list):
        return [strip_headers(v) for v in schema]
    return schema


def shaped(method: str, result: Mapping, era: str, server_info: Mapping) -> dict:
    """A result as its era writes it: in the modern one with its resultType ("complete"), the server's information in
    its _meta, and for a list or a read ttlMs and cacheScope; in the legacy one as it is."""
    out = dict(result)
    if era != "modern":
        return out
    out["resultType"] = "complete"
    if method in CACHED:
        out["ttlMs"] = TTL_MS
        out["cacheScope"] = SCOPE
    meta = dict(out.get("_meta") or {})
    meta[META_SERVER] = dict(server_info)
    out["_meta"] = meta
    return out


def error(code: int, message: str, data=None, rid=None) -> dict:
    """A JSON-RPC error answer (`rid` None: an answer to no request, as JSON-RPC writes one)."""
    err = {"code": code, "message": str(message)}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": err}


def answer(rid, result: Mapping) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": dict(result)}


def request_id(body) -> tuple[bool, object]:
    """Whether a message has an id JSON-RPC allows (a string, or a whole number), and that id."""
    if not isinstance(body, Mapping) or "id" not in body:
        return False, None
    rid = body["id"]
    if isinstance(rid, bool) or not isinstance(rid, (str, int)):
        return False, None
    return True, rid
