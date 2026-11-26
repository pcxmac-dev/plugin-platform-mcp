"""Liminal's own plugins, as an agent may see them: their statuses, read only, and the Connections picture.

Each machine plugin the platform has attached offers its status as its page shows it: the resource
liminal://platform/<plugin>/status and the read-only tool platform__<plugin>__status; the picture is
liminal://platform/connections and platform__connections. A status is asked through the platform (its `ask`), so
Connections draws this plugin reaching that one, and a status asks nothing of anyone by the project's rule. Never
offered: a protocol plugin's status (one whose hooks hold the route's, "rpc"), this one's included, since it holds
other agents' waiting calls. No other hook of a plugin is ever called from here: their reads can reach other hosts or
start programs, and their changes take confirmations an agent must never give."""
from __future__ import annotations

import json
from collections.abc import Mapping

from . import policy

SCHEME = "liminal:" + "//platform/"  # (put together here: no address is written whole in the code)
MIME = "application/json"
RESULT_MOST = 4 << 20  # bytes of a status as an agent is given it, at most
NOTHING = {"type": "object", "properties": {}, "additionalProperties": False}
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def status_uri(plugin: str) -> str:
    return f"{SCHEME}{plugin}/status"


CONNECTIONS_URI = SCHEME + policy.CONNECTIONS


class PlatformOrigin:
    """The origin "platform": the statuses of the plugins attached beside this one, and the Connections picture. `app`
    is the platform as the plugin was attached to it (its plugins(), ask(name, hook) and connections()); `own` this
    plugin's name."""

    name = policy.ORIGIN

    def __init__(self, app, own: str):
        self.app, self.own = app, own

    def plugins(self) -> list[str]:
        """The plugins whose statuses can be offered: attached machine plugins with a status, not a protocol plugin,
        not this one; in their names' order."""
        if self.app is None:
            return []
        try:
            faces = self.app.plugins() or {}
        except Exception:  # noqa: BLE001 - a platform that cannot say offers nothing
            return []
        out = []
        for name, face in (faces.items() if isinstance(faces, Mapping) else ()):
            hooks = face.get("hooks") if isinstance(face, Mapping) else None
            if not isinstance(name, str) or name == self.own or not isinstance(hooks, Mapping):
                continue
            if "rpc" in hooks or "status" not in hooks:
                continue
            if face.get("kind", "machine") != "machine":
                continue
            out.append(name)
        return sorted(out)

    def has_connections(self) -> bool:
        return self.app is not None and callable(getattr(self.app, "connections", None))

    def tools(self) -> list[dict]:
        out = [{"name": f"{p}__status", "title": f"{p}'s status",
                "description": f"The state of Liminal's {p} plugin, as its page shows it. Read only: it asks nothing "
                               "of anyone and changes nothing.",
                "inputSchema": dict(NOTHING), "annotations": dict(READ_ONLY)} for p in self.plugins()]
        if self.has_connections():
            out.append({"name": policy.CONNECTIONS, "title": "Connections",
                        "description": "Liminal's Connections picture: which program, plugin and host reached which, "
                                       "lately. Read only.",
                        "inputSchema": dict(NOTHING), "annotations": dict(READ_ONLY)})
        return out

    def resources(self) -> list[dict]:
        out = [{"uri": status_uri(p), "name": f"{p}__status", "title": f"{p}'s status", "mimeType": MIME,
                "description": f"The state of Liminal's {p} plugin, as its page shows it."} for p in self.plugins()]
        if self.has_connections():
            out.append({"uri": CONNECTIONS_URI, "name": policy.CONNECTIONS, "title": "Connections", "mimeType": MIME,
                        "description": "Liminal's Connections picture."})
        return out

    def prompts(self) -> list[dict]:
        return []

    def _read(self, what: str) -> str:
        """A status (or the picture) as JSON text, RESULT_MOST bytes at most. LookupError for anything not offered."""
        if what == policy.CONNECTIONS:
            if not self.has_connections():
                raise LookupError("the platform draws no Connections picture here")
            data = self.app.connections()
        else:
            if what not in self.plugins():
                raise LookupError(f"no plugin {what[:64]!r} offers its status here")
            data = self.app.ask(what, "status")
        text = json.dumps(data, ensure_ascii=False, default=str, sort_keys=True)
        if len(text.encode("utf-8")) > RESULT_MOST:
            raise ValueError(f"{what}'s status is more than {RESULT_MOST >> 20} MiB: it is not handed over")
        return text

    def call(self, tool: str, arguments, gone=None) -> dict:  # noqa: ARG002 - a status takes no arguments
        what = policy.CONNECTIONS if tool == policy.CONNECTIONS else tool.removesuffix("__status")
        return {"content": [{"type": "text", "text": self._read(what)}], "isError": False}

    def read(self, uri: str) -> dict:
        if uri == CONNECTIONS_URI:
            what = policy.CONNECTIONS
        elif uri.startswith(SCHEME) and uri.endswith("/status"):
            what = uri[len(SCHEME):-len("/status")]
        else:
            raise LookupError("no such resource of Liminal's")
        return {"contents": [{"uri": uri, "mimeType": MIME, "text": self._read(what)}]}

    def get_prompt(self, name, arguments):  # noqa: ARG002
        raise LookupError("Liminal's plugins offer no prompts")

    def digest(self, kind: str, name: str) -> str:  # noqa: ARG002 - the gateway's own: nothing to approve
        return ""
