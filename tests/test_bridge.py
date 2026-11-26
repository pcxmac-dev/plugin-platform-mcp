"""The stdio bridge (bridge.main(argv, stdin, stdout, stderr, opener, env), with text streams and a stand-in opener):
the headers on every POST; the session kept from initialize and DELETEd at the end of input; nothing written for a
202; the platform down a JSON-RPC error; the token never in its output; 127.0.0.1 the only address named; no proxy
and no redirect in its own opener; four requests in flight at most; nothing imported beyond the standard library."""
from __future__ import annotations

import ast
import io
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from plugin_platform_mcp import bridge

TOKEN = "launch-token-0123456789-abcdef"
SOURCE = Path(bridge.__file__)


class Reply:
    def __init__(self, status, data=b"", headers=None):
        self.status, self._data, self.headers = status, data, headers or {}

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, answer=None):
        self.sent: list[urllib.request.Request] = []
        self.answer = answer or self.platform
        self.lock = threading.Lock()

    def platform(self, request):
        message = json.loads(request.data) if request.data else None
        if request.get_method() == "DELETE":
            return Reply(204)
        if message.get("method") == "initialize":
            body = {"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": "2025-11-25"}}
            return Reply(200, json.dumps(body).encode(), {"Mcp-Session-Id": "sid-9"})
        if "id" not in message:
            return Reply(202)
        return Reply(200, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {}}).encode())

    def __call__(self, request, timeout=None):
        with self.lock:
            self.sent.append(request)
        return self.answer(request)


def run(lines, opener, env=None):
    out, err = io.StringIO(), io.StringIO()
    code = bridge.main(["--port", "8775"], io.StringIO("".join(json.dumps(m) + "\n" for m in lines)), out, err,
                       opener, {"LIMINAL_MCP_TOKEN": TOKEN} if env is None else env)
    return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}


def test_headers_on_every_post_and_the_session_kept_and_ended():
    opener = Opener()
    code, out, err = run([INIT], opener)
    assert code == 0 and out == [{"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-11-25"}}]
    first = opener.sent[0]
    assert first.full_url == "http:" + "//127.0.0.1:8775/api/machines/mcp/rpc"
    assert first.get_header("Authorization") == f"Bearer {TOKEN}" and first.get_header("X-liminal-charts") == "1"
    assert opener.sent[-1].get_method() == "DELETE" and opener.sent[-1].get_header("Mcp-session-id") == "sid-9"
    assert TOKEN not in json.dumps(out) and TOKEN not in err


def test_later_requests_carry_the_session_and_its_revision_and_a_202_writes_nothing():
    opener = Opener()
    bridge_ = bridge.Bridge(8775, TOKEN, io.StringIO(), io.StringIO(), opener)
    bridge_.send(INIT)
    bridge_.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    bridge_.send({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert opener.sent[1].get_header("Mcp-session-id") == "sid-9"
    assert opener.sent[2].get_header("Mcp-protocol-version") == "2025-11-25"
    written = bridge_.out.getvalue().splitlines()
    assert len(written) == 2  # the notification's 202 wrote nothing


def test_a_modern_request_carries_its_method_and_name():
    opener = Opener()
    b = bridge.Bridge(8775, TOKEN, io.StringIO(), io.StringIO(), opener)
    b.send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
        "name": "platform__docker__status", "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}})
    sent = opener.sent[0]
    assert sent.get_header("Mcp-method") == "tools/call" and sent.get_header("Mcp-name") == "platform__docker__status"
    assert sent.get_header("Mcp-protocol-version") == "2026-07-28" and sent.get_header("Mcp-session-id") is None


def test_the_platform_down_is_a_json_rpc_error():
    def down(request):
        raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

    code, out, _ = run([INIT, {"jsonrpc": "2.0", "method": "notifications/initialized"}], Opener(down))
    assert code == 0 and len(out) == 1
    assert out[0]["id"] == 1 and "does not answer at 127.0.0.1:8775: start it" in out[0]["error"]["message"]


def test_an_error_status_is_passed_on():
    def refused(request):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b'{"error": "no bearer token"}'))

    _, out, _ = run([INIT], Opener(refused))
    assert out[0]["id"] == 1 and "no bearer token" in out[0]["error"]["message"]


def test_no_token_is_said_on_stderr_and_never_printed():
    _, _, err = run([INIT], Opener(), env={})
    assert "no token in LIMINAL_MCP_TOKEN" in err


def test_its_opener_uses_no_proxy_and_follows_no_redirect(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http:" + "//proxy.example.test:3128")
    monkeypatch.setenv("HTTPS_PROXY", "http:" + "//proxy.example.test:3128")
    made = bridge.opener()
    # (an empty ProxyHandler opens nothing, so it is not among the handlers: what matters is that the default one,
    # which reads the environment and Windows' settings, is not there either)
    proxies = [h for h in made.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert all(h.proxies == {} for h in proxies)
    assert not any(h for h in made.handlers if type(h).__name__ == "ProxyHandler" and getattr(h, "proxies", None))
    redirect = next(h for h in made.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
    request = urllib.request.Request("http:" + "//127.0.0.1:8775/api/machines/mcp/rpc")
    try:
        redirect.redirect_request(request, None, 302, "Found", {}, "http:" + "//elsewhere.example.test/")
    except urllib.error.HTTPError as e:
        assert e.code == 302
    else:
        raise AssertionError("a redirect was followed")


def test_four_requests_in_flight_at_most():
    gate, inside, most = threading.Event(), [0], [0]
    lock = threading.Lock()

    def slow(request):
        with lock:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
        gate.wait(0.2)
        with lock:
            inside[0] -= 1
        message = json.loads(request.data)
        return Reply(200, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {}}).encode())

    lines = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(10)]
    _, out, _ = run(lines, Opener(slow))
    assert len(out) == 10 and most[0] <= bridge.MAX_FLIGHT


def test_it_imports_the_standard_library_alone_and_names_only_loopback():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 0}
    assert names <= set(sys.stdlib_module_names) | {"__future__"}
    assert "liminal" not in SOURCE.read_text(encoding="utf-8").replace("Liminal", "").replace("LIMINAL", "") \
        .replace("liminal-charts", "").lower().split("import")[1:].__repr__()
    hosts = {c.value for c in ast.walk(tree) if isinstance(c, ast.Constant) and isinstance(c.value, str)
             and c.value.count(".") == 3 and c.value.replace(".", "").isdigit()}
    assert hosts == {"127.0.0.1"}
