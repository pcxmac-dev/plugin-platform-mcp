"""The agents' side: one MCP request of one agent, as the platform's route hands it over (Streamable HTTP, JSON answers
only), answered in its era.

`serve(plugin, method, headers, body, client, gone)` answers (status, body or None, headers). The protocol base has
found the agent by its bearer token and held it to its rate before; the frame has checked the Host, the Origin, the
write header and the body's size.

- GET is answered 405 (Allow: POST, DELETE): no stream is offered toward agents. DELETE ends a legacy session.
- A notification, or a response, is answered 202 with no body.
- LEGACY (2025-11-25, 2025-06-18): initialize mints a session (Mcp-Session-Id: the agent's own, MAX_EACH of them for an
  agent and MAX_SESSIONS in all, ended after IDLE_S idle). Each later request names it, and the session's revision
  when it names one (else 400); an unknown or ended session, or another agent's, is answered 404.
- MODERN (2026-07-28): each request's _meta names its revision and the client's capabilities, and its headers repeat
  its method and name (else 400, HeaderMismatch); an unknown revision is answered 400, UnsupportedProtocolVersion, with
  the ones spoken; an unknown method 404. Mcp-Session-Id and Last-Event-ID are not read.

What an agent is shown is what it is granted (policy.py), in a fixed order: tools named <origin>__<tool>, resources by
the gateway's own addresses, prompts as tools are. A call whose rule asks waits for the user's answer on the page (the
base's `hold`), and is dropped once its request is gone; a refusal comes back as a tool result with isError and its
own words, so the model can read them."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
import urllib.parse
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass

from . import policy, revisions as rv

MAX_EACH = 8  # legacy sessions of one agent at most: a ninth ends its oldest
MAX_SESSIONS = 64  # and in all
IDLE_S = 1800.0  # a legacy session ends after this long idle
NAME_MOST = 128  # characters of a name an agent is shown
RESULT_MOST = 4 << 20  # bytes of a result handed to an agent, at most
SERVER_NAME = "liminal-platform-mcp"
MAPPED = "liminal-mcp:" + "///"  # a held server's resource, as the gateway names it (put together here)
INSTRUCTIONS = ("Liminal's MCP gateway. Each tool is named <origin>__<tool>: 'platform' for Liminal's own plugins' "
                "statuses (read only), else one of the MCP servers this machine holds. A call whose rule asks waits "
                "for its answer on Liminal's page; unanswered, nothing of it is done. You are shown only what you "
                "were granted there.")


@dataclass
class Session:
    agent: str
    version: str
    last: float
    ready: bool = False  # notifications/initialized seen


def server_info(plugin) -> dict:
    return {"name": SERVER_NAME, "title": "Liminal's MCP", "version": str(plugin.version or "")}


def capabilities() -> dict:
    return {"tools": {"listChanged": False}, "resources": {"listChanged": False}, "prompts": {"listChanged": False}}


def joined(origin: str, name: str) -> str:
    """A name as an agent is shown it: <origin>__<name>, NAME_MOST characters at most (a longer one cut and ended with a
    digest of the whole, so two never meet)."""
    whole = f"{origin}__{name}"
    if len(whole) <= NAME_MOST:
        return whole
    tail = "_" + hashlib.sha256(whole.encode("utf-8")).hexdigest()[:12]
    return whole[:NAME_MOST - len(tail)] + tail


def mapped_uri(server: str, uri: str) -> str:
    return f"{MAPPED}{server}/{urllib.parse.quote(str(uri), safe='')}"


def unmapped(uri: str) -> tuple[str, str] | None:
    """A gateway address read back: (the server, its own address); None for another."""
    if not isinstance(uri, str) or not uri.startswith(MAPPED):
        return None
    server, _, rest = uri[len(MAPPED):].partition("/")
    return (server, urllib.parse.unquote(rest)) if server and rest else None


# -- what an agent is shown -------------------------------------------------------------------------------------------
def _safe(call, default):
    try:
        out = call()
    except Exception:  # noqa: BLE001 - an origin that cannot say offers nothing now
        return default
    return out if isinstance(out, list) else default


def visible_tools(plugin, client: str) -> list[tuple[str, object, dict]]:
    """The tools `client` is shown, in a fixed order: (its name as shown, its origin, its definition as its origin
    gives it)."""
    grants = plugin.grants_of(client)
    out = []
    for origin in plugin.origins():
        for tool in _safe(origin.tools, []):
            name = tool.get("name") if isinstance(tool, Mapping) else None
            if isinstance(name, str) and name and policy.listed(grants, origin.name, name):
                out.append((joined(origin.name, name), origin, tool))
    return out


def visible_resources(plugin, client: str) -> list[tuple[str, object, dict]]:
    """The resources `client` is shown: (its address as shown, its origin, its definition)."""
    grants = plugin.grants_of(client)
    out = []
    for origin in plugin.origins():
        for res in _safe(origin.resources, []):
            uri = res.get("uri") if isinstance(res, Mapping) else None
            if not isinstance(uri, str) or not uri:
                continue
            if origin.name == policy.ORIGIN:
                if policy.status_on(grants, res.get("name", "").removesuffix("__status")):
                    out.append((uri, origin, res))
            elif policy.reads(grants, origin.name):
                out.append((mapped_uri(origin.name, uri), origin, res))
    return out


def visible_prompts(plugin, client: str) -> list[tuple[str, object, dict]]:
    grants = plugin.grants_of(client)
    out = []
    for origin in plugin.origins():
        if origin.name == policy.ORIGIN or not policy.reads(grants, origin.name):
            continue
        for prompt in _safe(origin.prompts, []):
            name = prompt.get("name") if isinstance(prompt, Mapping) else None
            if isinstance(name, str) and name:
                out.append((joined(origin.name, name), origin, prompt))
    return out


def _tool_shown(name: str, tool: Mapping) -> dict:
    out = {"name": name}
    for key in ("title", "description", "annotations"):
        if key in tool:
            out[key] = tool[key]
    out["inputSchema"] = rv.strip_headers(tool.get("inputSchema") or {"type": "object"})
    if "outputSchema" in tool:
        out["outputSchema"] = rv.strip_headers(tool["outputSchema"])
    return out


def _resource_shown(uri: str, res: Mapping) -> dict:
    out = {"uri": uri, "name": str(res.get("name") or uri)}
    for key in ("title", "description", "mimeType", "size"):
        if key in res:
            out[key] = res[key]
    return out


def _prompt_shown(name: str, prompt: Mapping) -> dict:
    out = {"name": name}
    for key in ("title", "description", "arguments"):
        if key in prompt:
            out[key] = prompt[key]
    return out


# -- answers ----------------------------------------------------------------------------------------------------------
def _json(status: int, data, headers=None) -> tuple:
    return status, data, dict(headers or {})


def _error(status: int, code: int, message: str, rid=None, data=None, headers=None) -> tuple:
    return _json(status, rv.error(code, message, data, rid), headers)


def _tool_error(words: str) -> dict:
    return {"content": [{"type": "text", "text": words}], "isError": True}


def _size(data) -> int:
    try:
        return len(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return 0


# -- the sessions (legacy) --------------------------------------------------------------------------------------------
def _sessions(plugin) -> OrderedDict:
    return plugin._rt.sessions


def _reap(plugin, now: float) -> None:
    with plugin._rt.state:
        gone = [sid for sid, s in _sessions(plugin).items() if now - s.last >= IDLE_S]
        for sid in gone:
            s = _sessions(plugin).pop(sid)
            plugin._rt.ended_sessions.append((s.agent, sid))
    _end_allowances(plugin)


def _end_allowances(plugin) -> None:
    with plugin._rt.state:
        ended, plugin._rt.ended_sessions = list(plugin._rt.ended_sessions), []
    for agent, sid in ended:
        plugin.end_session(agent, sid)


def _mint(plugin, client: str, version: str, now: float) -> str:
    sid = secrets.token_urlsafe(24)
    with plugin._rt.state:
        held = _sessions(plugin)
        mine = [k for k, s in held.items() if s.agent == client]
        while len(mine) >= MAX_EACH:
            old = mine.pop(0)
            held.pop(old, None)
            plugin._rt.ended_sessions.append((client, old))
        while len(held) >= MAX_SESSIONS:
            old, s = held.popitem(last=False)
            plugin._rt.ended_sessions.append((s.agent, old))
        held[sid] = Session(client, version, now)
    _end_allowances(plugin)
    return sid


def _session(plugin, client: str, sid: str, now: float) -> Session | None:
    with plugin._rt.state:
        s = _sessions(plugin).get(sid)
        if s is None or s.agent != client:
            return None
        s.last = now
        _sessions(plugin).move_to_end(sid)
        return s


def end_all(plugin) -> None:
    """Every session ended (the platform stops)."""
    with plugin._rt.state:
        _sessions(plugin).clear()


# -- the request ------------------------------------------------------------------------------------------------------
def serve(plugin, method: str, headers: Mapping[str, str], body, client: str, gone) -> tuple:
    now = plugin.out.clock()
    _reap(plugin, now)
    if method == "GET":
        return _json(405, {"error": "no stream is offered here: POST each message"}, {"Allow": "POST, DELETE"})
    if method == "DELETE":
        return _delete(plugin, headers, client)
    if method != "POST":
        return _json(405, {"error": f"{method[:8]} is not served here"}, {"Allow": "POST, DELETE"})
    if not isinstance(body, Mapping):
        return _error(400, rv.INVALID_REQUEST, "each POST holds one JSON-RPC message: no batch")
    if body.get("jsonrpc") != "2.0":
        return _error(400, rv.INVALID_REQUEST, "not a JSON-RPC 2.0 message")
    has_id, rid = rv.request_id(body)
    name = body.get("method")
    if not isinstance(name, str):
        if has_id and ("result" in body or "error" in body):
            return 202, None, {}  # a response of the agent's: nothing asked it one, nothing is done
        return _error(400, rv.INVALID_REQUEST, "a message names its method", rid if has_id else None)
    if not has_id:
        if "id" in body:
            return _error(400, rv.INVALID_REQUEST, "a request's id is a string or a whole number")
        return _notification(plugin, name, body, headers, client)
    era = rv.era_of(body, headers)
    if era == "modern":
        return _modern(plugin, name, rid, body, headers, client, gone)
    return _legacy(plugin, name, rid, body, headers, client, gone, now)


def _delete(plugin, headers, client: str) -> tuple:
    sid = headers.get(rv.SESSION, "").strip()
    if not sid:
        return _json(400, {"error": "DELETE ends a session: name it (Mcp-Session-Id)"})
    with plugin._rt.state:
        s = _sessions(plugin).get(sid)
        if s is None or s.agent != client:
            s = None
        else:
            del _sessions(plugin)[sid]
    if s is None:
        return _json(404, {"error": "no such session of this agent"})
    plugin.end_session(client, sid)
    return 204, None, {}


def _notification(plugin, name: str, body, headers, client: str) -> tuple:
    if name == "notifications/cancelled":
        params = body.get("params") if isinstance(body.get("params"), Mapping) else {}
        key = params.get("requestId")
        if isinstance(key, (str, int)) and not isinstance(key, bool):
            sid = headers.get(rv.SESSION, "").strip()
            plugin.cancel_held(client, _key(sid, key))
    elif name == "notifications/initialized":
        sid = headers.get(rv.SESSION, "").strip()
        with plugin._rt.state:
            s = _sessions(plugin).get(sid)
            if s is not None and s.agent == client:
                s.ready = True
    return 202, None, {}


def _key(sid: str, rid) -> str:
    """A held call's key, as its agent's cancel names it: its session and its request's id."""
    return f"{sid}:{json.dumps(rid)}"


def _legacy(plugin, name, rid, body, headers, client, gone, now) -> tuple:
    if name == "initialize":
        params = body.get("params") if isinstance(body.get("params"), Mapping) else {}
        version = rv.legacy_answer(params.get("protocolVersion"))
        sid = _mint(plugin, client, version, now)
        result = {"protocolVersion": version, "capabilities": capabilities(), "serverInfo": server_info(plugin),
                  "instructions": INSTRUCTIONS}
        plugin.record(client, name, "", "answered", era=version, kind="read")
        return _json(200, rv.answer(rid, result), {"Mcp-Session-Id": sid})
    sid = headers.get(rv.SESSION, "").strip()
    if not sid:
        return _error(400, rv.INVALID_REQUEST, "no session: initialize first, then name its Mcp-Session-Id", rid)
    session = _session(plugin, client, sid, now)
    if session is None:
        return _error(404, rv.INVALID_REQUEST, "no such session: it ended, or it is not this agent's; initialize "
                                               "again", rid)
    named = headers.get(rv.VERSION, "").strip()
    if named and named != session.version:
        return _error(400, rv.INVALID_REQUEST, f"this session speaks {session.version}, not {named[:20]}", rid)
    if name not in rv.LEGACY_METHODS:
        return _error(200, rv.METHOD_NOT_FOUND, f"{name[:80]} is not served here", rid)
    return _method(plugin, name, rid, body, client, gone, session.version, "legacy", sid)


def _modern(plugin, name, rid, body, headers, client, gone) -> tuple:
    try:
        said_method = rv.header_value(headers.get(rv.METHOD))
        said_version = rv.header_value(headers.get(rv.VERSION))
        said_name = rv.header_value(headers.get(rv.NAME)) if rv.NAME in headers else None
    except rv.HeaderError as e:
        return _error(400, rv.HEADER_MISMATCH, str(e), rid)
    if not said_method:
        return _error(400, rv.HEADER_MISMATCH, "Mcp-Method is missing", rid)
    if said_method != name:
        return _error(400, rv.HEADER_MISMATCH, "Mcp-Method does not match the request's method", rid)
    if not said_version:
        return _error(400, rv.HEADER_MISMATCH, "MCP-Protocol-Version is missing", rid)
    meta = rv.meta_of(body)
    version = meta.get(rv.META_VERSION)
    if not isinstance(version, str) or not version or not isinstance(meta.get(rv.META_CAPABILITIES), Mapping):
        return _error(400, rv.INVALID_PARAMS, f"_meta names {rv.META_VERSION} and {rv.META_CAPABILITIES}", rid)
    if said_version != version:
        return _error(400, rv.HEADER_MISMATCH, "MCP-Protocol-Version does not match the request's _meta", rid)
    if version not in rv.MODERN:
        return _error(400, rv.UNSUPPORTED_VERSION, f"{version[:20]} is not spoken here", rid,
                      {"supported": list(rv.ALL), "requested": version})
    if name not in rv.MODERN_METHODS:
        return _error(404, rv.METHOD_NOT_FOUND, f"{name[:80]} is not served here", rid)
    field = rv.NAMED.get(name)
    if field:
        params = body.get("params") if isinstance(body.get("params"), Mapping) else {}
        value = params.get(field)
        if said_name is None or not said_name:
            return _error(400, rv.HEADER_MISMATCH, "Mcp-Name is missing", rid)
        if not isinstance(value, str) or said_name != value:
            return _error(400, rv.HEADER_MISMATCH, "Mcp-Name does not match the request's params", rid)
    if name == "server/discover":
        result = {"supportedVersions": list(rv.ALL), "capabilities": capabilities(), "instructions": INSTRUCTIONS}
        plugin.record(client, name, "", "answered", era=version, kind="read")
        return _json(200, rv.answer(rid, rv.shaped(name, result, "modern", server_info(plugin))))
    return _method(plugin, name, rid, body, client, gone, version, "modern", "")


def _method(plugin, name, rid, body, client, gone, version, era, sid) -> tuple:
    params = body.get("params") if isinstance(body.get("params"), Mapping) else {}
    if name == "ping":
        return _json(200, rv.answer(rid, {}))
    if name == "tools/list":
        tools = [_tool_shown(n, t) for n, _, t in visible_tools(plugin, client)]
        result, what = {"tools": tools}, f"{len(tools)} tools"
    elif name == "resources/list":
        res = [_resource_shown(u, r) for u, _, r in visible_resources(plugin, client)]
        result, what = {"resources": res}, f"{len(res)} resources"
    elif name == "resources/templates/list":
        result, what = {"resourceTemplates": []}, "none"
    elif name == "prompts/list":
        prompts = [_prompt_shown(n, p) for n, _, p in visible_prompts(plugin, client)]
        result, what = {"prompts": prompts}, f"{len(prompts)} prompts"
    elif name == "tools/call":
        return _call(plugin, rid, params, client, gone, version, era, sid)
    elif name == "resources/read":
        return _read(plugin, rid, params, client, version, era)
    elif name == "prompts/get":
        return _prompt(plugin, rid, params, client, version, era)
    else:
        return _error(200 if era == "legacy" else 404, rv.METHOD_NOT_FOUND, f"{name[:80]} is not served here", rid)
    plugin.record(client, name, what, "answered", era=version, kind="read", size=_size(result))
    return _json(200, rv.answer(rid, rv.shaped(name, result, era, server_info(plugin))))


def _call(plugin, rid, params, client, gone, version, era, sid) -> tuple:
    began = time.perf_counter()
    name, arguments = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or not isinstance(arguments, Mapping):
        return _error(200 if era == "legacy" else 400, rv.INVALID_PARAMS, "tools/call names a tool and its "
                                                                          "arguments (an object)", rid)
    found = next(((o, t) for n, o, t in visible_tools(plugin, client) if n == name), None)
    if found is None:
        plugin.record(client, "tools/call", name, "denied by rule", era=version, arguments=arguments)
        return _error(200 if era == "legacy" else 400, rv.INVALID_PARAMS, f"no tool {name[:128]!r} is yours here",
                      rid)
    origin, tool = found
    digest = _digest(origin, "tool", tool["name"])
    rule = policy.rule_for(plugin.grants_of(client), origin.name, tool["name"])
    decision = "allowed"
    if rule in ("ask", "ask twice"):
        held = plugin.hold(client, name, dict(arguments), words=policy.words(client, origin.name, tool["name"], rule),
                           twice=rule == "ask twice", gone=gone, key=_key(sid, rid), session=sid)
        if not held.allowed:
            ends = {"deny": "asked and denied", "timeout": "timed out", "gone": "dropped", "cancelled": "dropped",
                    "stopped": "dropped", "refused": "denied by rule"}
            plugin.record(client, "tools/call", name, ends.get(held.answer, "denied by rule"), era=version,
                          ms=_ms(began), digest=digest, arguments=arguments)
            return _json(200, rv.answer(rid, rv.shaped("tools/call", _tool_error(held.words), era,
                                                       server_info(plugin))))
        decision = "asked and allowed"
    try:
        result = origin.call(tool["name"], dict(arguments), gone)
        result = _checked_result(plugin, result)
    except Exception as e:  # noqa: BLE001 - the model reads why, in words without a secret
        plugin.record(client, "tools/call", name, "failed", era=version, ms=_ms(began), digest=digest,
                      arguments=arguments)
        words = plugin._scrubbed(f"{name} failed: {str(e)[:400] or type(e).__name__}")
        return _json(200, rv.answer(rid, rv.shaped("tools/call", _tool_error(words), era, server_info(plugin))))
    plugin.record(client, "tools/call", name, decision, era=version, ms=_ms(began), size=_size(result),
                  digest=digest, arguments=arguments)
    return _json(200, rv.answer(rid, rv.shaped("tools/call", result, era, server_info(plugin))))


def _checked_result(plugin, result) -> dict:
    """A server's result as an agent is handed it: a dict, RESULT_MOST bytes at most, every secret the plugin knows
    masked in it."""
    if not isinstance(result, Mapping):
        raise ValueError("its server answered no result")
    try:  # (strict JSON, as the platform's route sends it)
        text = json.dumps(result, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("its server answered what is not JSON (NaN, Infinity or a value JSON has not)") from None
    if len(text.encode("utf-8")) > RESULT_MOST:
        raise ValueError(f"its result is more than {RESULT_MOST >> 20} MiB: it is not handed over")
    scrubbed = plugin._scrubbed(text)
    return dict(json.loads(scrubbed)) if scrubbed != text else dict(result)


def _read(plugin, rid, params, client, version, era) -> tuple:
    began = time.perf_counter()
    uri = params.get("uri")
    found = next(((o, r) for u, o, r in visible_resources(plugin, client) if u == uri), None)
    if found is None:
        plugin.record(client, "resources/read", str(uri)[:200], "denied by rule", era=version, kind="read")
        return _error(200 if era == "legacy" else 400, rv.INVALID_PARAMS, "no such resource is yours here", rid)
    origin, res = found
    try:
        result = _checked_result(plugin, origin.read(res["uri"]))
        if isinstance(uri, str) and origin.name != policy.ORIGIN:
            result["contents"] = [{**c, "uri": mapped_uri(origin.name, c.get("uri", res["uri"]))}
                                  if isinstance(c, Mapping) else c for c in result.get("contents") or []]
    except Exception as e:  # noqa: BLE001
        plugin.record(client, "resources/read", uri, "failed", era=version, kind="read", ms=_ms(began))
        return _error(200 if era == "legacy" else 400, rv.INTERNAL_ERROR,
                      plugin._scrubbed(f"it could not be read: {str(e)[:400]}"), rid)
    plugin.record(client, "resources/read", uri, "answered", era=version, kind="read", ms=_ms(began),
                  size=_size(result), digest=_digest(origin, "resource", res["uri"]))
    return _json(200, rv.answer(rid, rv.shaped("resources/read", result, era, server_info(plugin))))


def _prompt(plugin, rid, params, client, version, era) -> tuple:
    began = time.perf_counter()
    name, arguments = params.get("name"), params.get("arguments") or {}
    found = next(((o, p) for n, o, p in visible_prompts(plugin, client) if n == name), None)
    if found is None or not isinstance(arguments, Mapping):
        plugin.record(client, "prompts/get", str(name)[:200], "denied by rule", era=version, kind="read")
        return _error(200 if era == "legacy" else 400, rv.INVALID_PARAMS, "no such prompt is yours here", rid)
    origin, prompt = found
    try:
        result = _checked_result(plugin, origin.get_prompt(prompt["name"], dict(arguments)))
    except Exception as e:  # noqa: BLE001
        plugin.record(client, "prompts/get", name, "failed", era=version, kind="read", ms=_ms(began))
        return _error(200 if era == "legacy" else 400, rv.INTERNAL_ERROR,
                      plugin._scrubbed(f"it could not be read: {str(e)[:400]}"), rid)
    plugin.record(client, "prompts/get", name, "answered", era=version, kind="read", ms=_ms(began),
                  size=_size(result), digest=_digest(origin, "prompt", prompt["name"]), arguments=arguments)
    return _json(200, rv.answer(rid, rv.shaped("prompts/get", result, era, server_info(plugin))))


def _digest(origin, kind: str, name: str) -> str:
    try:
        return str(origin.digest(kind, name) or "")
    except Exception:  # noqa: BLE001
        return ""


def _ms(began: float) -> float:
    return (time.perf_counter() - began) * 1000.0
