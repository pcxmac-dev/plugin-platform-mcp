"""Liminal's MCP bridge: a stdio MCP server for an agent that starts only stdio servers, carrying each message to the
MCP plugin's route on this machine's platform.

It is run by its own path, under the platform's Python, as the harness's console child (no window opens):

    python -I -S bridge.py --port 8775

It uses the standard library alone and imports nothing of the plugin or of Liminal. It reads newline-delimited
JSON-RPC from its standard input and POSTs each message to 127.0.0.1:<port>/api/machines/mcp/rpc (the address is
written here, and no other is ever reached), with the agent's token from LIMINAL_MCP_TOKEN in its environment, the
platform's write header, the session it keeps from initialize's answer, the revision, and Mcp-Method and Mcp-Name for
a 2026-07-28 request. No proxy is used (HTTP_PROXY, HTTPS_PROXY and Windows' proxy settings never are) and no
redirect followed. Each answer is written to its standard output as one line; a 202 writes nothing. It runs at most
MAX_FLIGHT requests at once, so a call waiting for the user's answer does not hold up a ping. When the platform does
not answer, the request gets a JSON-RPC error saying so. At the end of its input it ends its session (DELETE) and
exits with 0. It never prints the token and writes nothing to disk."""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import threading
import urllib.error
import urllib.request

HOST = "127.0.0.1"
ROUTE = "/api/machines/mcp/rpc"
TOKEN_VARIABLE = "LIMINAL_MCP_TOKEN"
MAX_FLIGHT = 4
TIMEOUT_S = 660.0  # a call held for the user's answer (600 s at most), then run
MODERN = ("2026-07-28",)
NAMED = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        raise urllib.error.HTTPError(req.full_url, code, "a redirect is not followed", headers, fp)


def opener():
    """The bridge's own opener: no proxy of any kind, no redirect."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _header_of(value: str) -> str:
    text = str(value)
    if text and all(0x21 <= ord(c) <= 0x7E for c in (text[0], text[-1])) and all(0x20 <= ord(c) <= 0x7E for c in text) \
            and not text.startswith("=?base64?"):
        return text
    return "=?base64?" + base64.b64encode(text.encode("utf-8")).decode("ascii") + "?="


class Bridge:
    def __init__(self, port: int, token: str, out, err, open_=None):
        self.url = f"http://{HOST}:{int(port)}{ROUTE}"
        self.port = int(port)
        self.token = token
        self.out, self.err = out, err
        self.open = open_ or opener().open
        self.session = ""
        self.version = ""
        self.writing = threading.Lock()
        self.flight = threading.Semaphore(MAX_FLIGHT)

    def _headers(self, message) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json", "X-Liminal-Charts": "1",
                   "Authorization": f"Bearer {self.token}"}
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        modern = meta.get("io.modelcontextprotocol/protocolVersion")
        if isinstance(modern, str) and modern:
            headers["MCP-Protocol-Version"] = modern
            method = message.get("method")
            if isinstance(method, str):
                headers["Mcp-Method"] = _header_of(method)
                field = NAMED.get(method)
                if field and isinstance(params.get(field), str):
                    headers["Mcp-Name"] = _header_of(params[field])
        else:
            if self.session:
                headers["Mcp-Session-Id"] = self.session
            if self.version:
                headers["MCP-Protocol-Version"] = self.version
        return headers

    def _write(self, message) -> None:
        line = json.dumps(message, separators=(",", ":"), ensure_ascii=False)
        with self.writing:
            self.out.write(line + "\n")
            self.out.flush()

    def _down(self, message, why: str) -> None:
        if isinstance(message, dict) and "id" in message and "method" in message:
            words = f"Liminal's platform does not answer at {HOST}:{self.port}: start it ({why})"
            self._write({"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32603, "message": words}})

    def send(self, message) -> None:
        body = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.url, data=body, headers=self._headers(message), method="POST")
        try:
            with self.open(request, timeout=TIMEOUT_S) as reply:
                status, data = reply.status, reply.read()
                session = reply.headers.get("Mcp-Session-Id") if reply.headers is not None else None
        except urllib.error.HTTPError as e:
            status, data, session = e.code, (e.read() if e.fp is not None else b""), None
        except (urllib.error.URLError, OSError) as e:
            self._down(message, type(e).__name__)
            return
        if isinstance(message, dict) and message.get("method") == "initialize" and session:
            self.session = session
            try:
                self.version = json.loads(data)["result"]["protocolVersion"]
            except (ValueError, KeyError, TypeError):
                pass
        if status == 202 or not data:
            return
        try:
            answer = json.loads(data)
        except ValueError:
            self._down(message, f"it answered {status} without JSON")
            return
        if isinstance(answer, dict) and "jsonrpc" not in answer and "error" in answer and "id" in message:
            answer = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32603, "message": str(answer["error"])}}
        if isinstance(message, dict) and "id" in message and "method" in message:
            self._write(answer)

    def _one(self, message) -> None:
        try:
            self.send(message)
        finally:
            self.flight.release()

    def run(self, lines) -> int:
        threads = []
        for line in lines:
            text = line.strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except ValueError:
                self._write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
                continue
            self.flight.acquire()
            thread = threading.Thread(target=self._one, args=(message,), daemon=True)
            thread.start()
            threads.append(thread)
            threads = [t for t in threads if t.is_alive()]
        for thread in threads:
            thread.join()
        self.end()
        return 0

    def end(self) -> None:
        if not self.session:
            return
        request = urllib.request.Request(self.url, headers={"X-Liminal-Charts": "1", "Mcp-Session-Id": self.session,
                                                           "Authorization": f"Bearer {self.token}"}, method="DELETE")
        try:
            with self.open(request, timeout=5.0):
                pass
        except (urllib.error.URLError, OSError):
            pass
        self.session = ""


def main(argv=None, stdin=None, stdout=None, stderr=None, open_=None, env=None) -> int:
    parser = argparse.ArgumentParser(prog="bridge.py", description="Liminal's MCP bridge (stdio to the platform)")
    parser.add_argument("--port", type=int, default=8775)
    args = parser.parse_args(argv)
    out, err = stdout or sys.stdout, stderr or sys.stderr
    token = (env if env is not None else os.environ).get(TOKEN_VARIABLE, "")
    if not token:
        err.write(f"Liminal's MCP bridge: no token in {TOKEN_VARIABLE}: the harness that started it hands one over\n")
    return Bridge(args.port, token, out, err, open_).run(stdin if stdin is not None else sys.stdin)


if __name__ == "__main__":
    sys.exit(main())
