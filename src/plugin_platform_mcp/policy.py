"""What an agent may list and call, and the words of each decision (pure: the grants are handed in).

A grant names what it reaches, as the protocol base keeps it ({what: how}, one pair for each agent):

- "server:<s>": every tool of the server s, taken as one of RULES (allow, ask, ask twice, deny);
- "tool:<s>/<tool>": one of its tools taken otherwise, MAX_EXCEPTIONS of them for a server at most (a tool's name of
  other characters than a grant holds is named by its digest: "tool:<s>/=<16 hex>");
- "resources:<s>": its resources and prompts, "on" or "off";
- "status:<plugin>": the status of one of Liminal's plugins, "on" or "off";
- "connections": the platform's Connections picture, "on" or "off".

A new agent is granted nothing, and what is not granted is not listed: a call of a tool it is not shown is answered as
a tool it does not have. A tool's annotations only suggest a rule (the server's own words, which MCP takes as
untrusted unless the server is); the rule is the user's."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping

ORIGIN = "platform"  # the origin of Liminal's own plugins' statuses
RULES = ("allow", "ask", "ask twice", "deny")
SWITCH = ("on", "off")
CONNECTIONS = "connections"
MAX_EXCEPTIONS = 64  # tools of one server taken otherwise than its rule, at most
SAFE = re.compile(r"^[A-Za-z0-9_.:/@+=-]{1,120}$")  # a tool's name as a grant can hold it


def server_what(server: str) -> str:
    return f"server:{server}"


def tool_what(server: str, tool: str) -> str:
    """A grant's name for one tool of a server: its name as it is, or its digest where it holds other characters."""
    name = str(tool)
    if not SAFE.fullmatch(name):
        name = "=" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    return f"tool:{server}/{name}"


def resources_what(server: str) -> str:
    return f"resources:{server}"


def server_of(what: str) -> str:
    """The server a grant names ("server:<s>", "tool:<s>/<tool>" or "resources:<s>"), or "" for any other grant."""
    for prefix in ("server:", "resources:"):
        if what.startswith(prefix):
            return what[len(prefix):]
    if what.startswith("tool:"):
        return what[5:].split("/", 1)[0]
    return ""


def holds(grants: Mapping[str, str], server: str) -> bool:
    """Whether these grants reach a server at all: its rule, one of its tools or its resources granted."""
    return any(how not in (None, "deny", "off") and server_of(what) == server for what, how in grants.items())


def status_what(plugin: str) -> str:
    return f"status:{plugin}"


def rule_for(grants: Mapping[str, str], origin: str, tool: str) -> str:
    """How a call of `tool` of `origin` is taken for an agent with these grants: one of RULES ("deny" for anything not
    granted). Liminal's statuses are read only: granted ("on"), they are allowed."""
    if origin == ORIGIN:
        what = CONNECTIONS if tool == CONNECTIONS else status_what(tool.removesuffix("__status"))
        return "allow" if grants.get(what) == "on" else "deny"
    own = grants.get(tool_what(origin, tool))
    if own in RULES:
        return own
    rule = grants.get(server_what(origin))
    return rule if rule in RULES else "deny"


def listed(grants: Mapping[str, str], origin: str, tool: str) -> bool:
    """Whether an agent is shown a tool: one it may call, at once or once asked."""
    return rule_for(grants, origin, tool) != "deny"


def reads(grants: Mapping[str, str], origin: str) -> bool:
    """Whether an agent is shown a server's resources and prompts."""
    return grants.get(resources_what(origin)) == "on"


def status_on(grants: Mapping[str, str], plugin: str) -> bool:
    what = CONNECTIONS if plugin == CONNECTIONS else status_what(plugin)
    return grants.get(what) == "on"


def exceptions(grants: Mapping[str, str], server: str) -> int:
    """How many tools of `server` an agent's grants take otherwise than its rule."""
    prefix = f"tool:{server}/"
    return sum(1 for what in grants if what.startswith(prefix))


def suggested(annotations) -> str:
    """The rule a tool's annotations suggest, to pre-fill Grant… (never applied by itself): "ask twice" for one that
    says it destroys, "allow" for one that says it only reads and reaches nothing outside, "ask" otherwise."""
    said = annotations if isinstance(annotations, Mapping) else {}
    if said.get("destructiveHint") is True:
        return "ask twice"
    if said.get("readOnlyHint") is True and said.get("openWorldHint") is False:
        return "allow"
    return "ask"


def words(agent: str, origin: str, tool: str, rule: str) -> str:
    """What the gateway says of a call held for the user, in its own words (never the server's)."""
    said = f"{agent} asks to call {tool} of the MCP server {origin}, as its grant says ({rule})"
    if rule == "ask twice":
        said += ": allowing it is confirmed a second time, with its exact arguments"
    return said
