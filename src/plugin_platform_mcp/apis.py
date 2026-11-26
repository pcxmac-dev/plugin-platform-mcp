"""What the MCP plugin attaches to (plugin API 2.2; the user, 2026-11-11: "each plugin should reflect the the API its
attached to, and present links that provide documentation ... it should also expose more of what the API is about"):
the Model Context Protocol on both of its sides (the agents', the servers'), the reference servers its Catalogue pins,
the specification's schema files, uv and npm, and Windows' own MCP registry, looked for and not used. The pages are
the makers' own, as the checks made before the build read them on 2026-11-18 (liminal_libs.sources.apis.dead_links
checks them, LIMINAL_VENDOR_PAGES=1). Nothing of the official MCP SDK is used."""
from __future__ import annotations

from liminal_libs.sources.apis import Api, Area, Call, Link

VERIFIED = "2026-11-18"
AGENTS = "Model Context Protocol, agents' side"
SERVERS = "Model Context Protocol, servers' side"
REFERENCE = "MCP reference servers"
SCHEMAS = "MCP specification's schema files"
TOOLS = "uv, and Node.js and npm"
ODR = "Windows On-device Agent Registry"

_SITE = "https://modelcontextprotocol.io/"
_SPEC = _SITE + "specification/2026-07-28/"
_OLD = _SITE + "specification/2025-11-25/"
_SPEC_REPO = "https://github.com/modelcontextprotocol/modelcontextprotocol"
_SERVERS = "https://github.com/modelcontextprotocol/servers"

_CALLS = ("initialize", "server/discover", "ping (legacy)", "tools/list", "tools/call", "resources/list",
          "resources/read", "prompts/list", "prompts/get", "notifications/initialized", "notifications/cancelled")

AGENTS_API = Api(
    name=AGENTS, maker="the Model Context Protocol project (a Series of LF Projects, LLC)", kind="rpc",
    about=("MCP toward this machine's agents: the plugin is one MCP server for all of them, on the platform's own port "
           "(the route /api/machines/mcp/rpc), each agent known by its own bearer token and shown only what it was "
           "granted. Streamable HTTP with JSON answers only, in both eras: the legacy one (2025-11-25, 2025-06-18: "
           "initialize and a session) and 2026-07-28 (server/discover, each request's _meta, its headers checked "
           "against its body). A stdio bridge serves agents that start only stdio servers."),
    base="the platform's own address, 127.0.0.1, at /api/machines/mcp/rpc",
    version="2026-07-28, 2025-11-25 and 2025-06-18",
    auth="a bearer token for each agent: a hand-wired one shown once, a launch token handed to a harness's window",
    limits=("an agent's rate (60 requests a minute by default), 8 sessions an agent and 64 in all, 4 calls waiting "
            "for one agent and 16 in all, a result of 4 MiB at most"),
    costs="free: the protocol is open (Apache-2.0 for new parts of its specification, MIT for the rest)",
    links=(
        Link("Versioning", _SITE + "specification/versioning", "docs"),
        Link("Streamable HTTP (2026-07-28)", _SPEC + "basic/transports/streamable-http", "reference"),
        Link("stdio (2026-07-28)", _SPEC + "basic/transports/stdio", "reference"),
        Link("Versions and discovery", _SPEC + "basic/versioning", "reference"),
        Link("Tools", _SPEC + "server/tools", "reference"),
        Link("Resources", _SPEC + "server/resources", "reference"),
        Link("Prompts", _SPEC + "server/prompts", "reference"),
        Link("What 2026-07-28 changed", _SPEC + "changelog", "changelog"),
        Link("Transports (2025-11-25)", _OLD + "basic/transports", "reference"),
        Link("Security best practices", _SITE + "docs/2026-07-28/tutorials/security/security_best_practices",
             "guide"),
        Link("A local server's security", _SITE + "docs/2026-07-28/tutorials/security/local-server-security",
             "guide"),
    ),
    areas=(
        Area("Lifecycle", "initialize and its session (legacy); server/discover and each request's _meta (2026-07-28)",
             _SPEC + "basic/versioning",
             covered="both eras, decided for each request; an older revision asked for is answered with 2025-11-25"),
        Area("Tools", "tools/list and tools/call", _SPEC + "server/tools",
             covered=("named <origin>__<tool>, listed as granted, a call whose rule asks held for your answer on "
                      "the page")),
        Area("Resources and prompts", "resources/list, resources/read, prompts/list, prompts/get",
             _SPEC + "server/resources",
             covered="Liminal's statuses as resources, and a held server's as the gateway's own addresses"),
        Area("Subscriptions, logging, completion, tasks", "subscriptions/listen, logging/setLevel, completion/complete, "
                                                         "the Tasks extension", _SPEC + "changelog"),
        Area("Sampling, roots, elicitation", "requests of a server's toward its client", _SPEC + "changelog"),
    ),
    calls=tuple(Call(c, f"{c}, answered for an agent", "Lifecycle" if c in ("initialize", "server/discover",
                                                                             "ping (legacy)",
                                                                             "notifications/initialized")
                     else "Resources and prompts" if c.startswith(("resources", "prompts")) else "Tools",
                     used="answered as its era writes it") for c in _CALLS) + (
        Call("subscriptions/listen", "a stream of change notifications", "Subscriptions, logging, completion, tasks"),
        Call("logging/setLevel", "a log level for the session", "Subscriptions, logging, completion, tasks"),
        Call("completion/complete", "completions of a prompt's arguments", "Subscriptions, logging, completion, tasks"),
        Call("sampling/createMessage", "a server asking its client's model", "Sampling, roots, elicitation"),
    ),
    verified=VERIFIED,
)

SERVERS_API = Api(
    name=SERVERS, maker="the Model Context Protocol project", kind="rpc",
    about=("MCP toward the servers it holds: the plugin is their client, over stdio for a command (its own windowless "
           "child) and Streamable HTTP for an address, in the protocol each server's definition names (legacy, auto "
           "or 2026-07-28). It declares no sampling, roots or elicitation, answers a server's ping and refuses its "
           "other requests, and drops an upstream's instructions."),
    base="each server's command, or its https address",
    version="2026-07-28, 2025-11-25 and 2025-06-18",
    auth="none of its own; a server's secrets, kept through the login, in its environment or a header",
    limits="256 tools, 256 prompts and 256 resources a server, a definition of 64 KiB and a catalogue of 1 MiB",
    costs="free",
    links=(Link("stdio", _SPEC + "basic/transports/stdio", "reference"),
           Link("Streamable HTTP", _SPEC + "basic/transports/streamable-http", "reference"),
           Link("Tools", _SPEC + "server/tools", "reference")),
    areas=(Area("Handshake and lists", "initialize or server/discover, then each list paged", _SPEC + "basic/versioning",
                covered="each list paged within its bounds, each definition approved by its digest"),
           Area("Calls", "tools/call, resources/read, prompts/get", _SPEC + "server/tools",
                covered="only an approved definition, only for a granted agent; Mcp-Param-* headers toward a modern "
                        "HTTP server"),
           Area("OAuth", "a server that asks its client to sign in", _SPEC + "basic/authorization")),
    calls=(Call("initialize", "the legacy handshake", "Handshake and lists", used="legacy and auto servers"),
           Call("server/discover", "what a modern server speaks", "Handshake and lists", used="auto and 2026-07-28"),
           Call("tools/list, prompts/list, resources/list", "a server's catalogue", "Handshake and lists",
                used="Look at its tools…, and before its first call once started"),
           Call("tools/call", "one tool's call", "Calls", used="an allowed call of an agent's", writes=True),
           Call("resources/read, prompts/get", "a resource, a prompt", "Calls", used="for a granted agent"),
           Call("OAuth's resource metadata", "where a server says to sign in", "OAuth")),
    verified=VERIFIED,
)

REFERENCE_API = Api(
    name=REFERENCE, maker="the Model Context Protocol project", kind="command",
    about=("The reference servers its Catalogue pins (servers tag v2.5.0): git and time on PyPI, filesystem and memory "
           "on npm, each installed only on a click, its size, hosts and licence said first. The fetch server is left "
           "out: it reaches any address an agent names."),
    base="each installed server's command, in the plugin's folder (servers/<name>/<version>)",
    version="mcp-server-git 2026.11.18, mcp-server-time 2026.11.18, server-filesystem 2.4.0, server-memory 2.2.1",
    auth="none",
    limits="one git server for each repository; the memory server once for each agent",
    costs="free: MIT, or Apache-2.0 for new parts and MIT for the rest",
    links=(Link("modelcontextprotocol/servers", _SERVERS, "source"),
           Link("mcp-server-git on PyPI", "https://pypi.org/project/mcp-server-git/2026.11.18/", "reference"),
           Link("mcp-server-time on PyPI", "https://pypi.org/project/mcp-server-time/2026.11.18/", "reference"),
           Link("server-filesystem on npm",
                "https://www.npmjs.com/package/@modelcontextprotocol/server-filesystem/v/2.4.0", "reference"),
           Link("server-memory on npm", "https://www.npmjs.com/package/@modelcontextprotocol/server-memory/v/2.2.1",
                "reference"),
           Link("Its security advisories", _SERVERS + "/security/advisories", "terms")),
    areas=(Area("Git", "one repository's history and working tree", _SERVERS + "/tree/v2.5.0/src/git",
                covered="always started with --repository <the folder chosen at install>"),
           Area("Filesystem", "the folders it is given", _SERVERS + "/tree/v2.5.0/src/filesystem",
                covered="--confine-roots and each folder's .git read-only; a path with a .git segment refused"),
           Area("Memory", "a knowledge graph in a file", _SERVERS + "/tree/v2.5.0/src/memory",
                covered="one file for each agent (MEMORY_FILE_PATH)"),
           Area("Time", "this machine's clock and time zones", _SERVERS + "/tree/v2.5.0/src/time"),
           Area("Fetch", "any address an agent names", _SERVERS + "/tree/v2.5.0/src/fetch")),
    calls=(Call("mcp-server-git --repository FOLDER", "the git server", "Git", used="once installed"),
           Call("mcp-server-filesystem --confine-roots FOLDER…", "the filesystem server", "Filesystem",
                used="once installed"),
           Call("mcp-server-memory", "the memory server", "Memory", used="once installed, for one agent"),
           Call("mcp-server-time", "the time server", "Time", used="once installed"),
           Call("mcp-server-fetch", "the fetch server", "Fetch")),
    verified=VERIFIED,
)

SCHEMAS_API = Api(
    name=SCHEMAS, maker="the Model Context Protocol project", kind="file",
    about=("The specification's schema.json of each revision it speaks, which its golden answers are checked against "
           "once they are kept beside its tests: 2025-06-18 (107,522 bytes), 2025-11-25 (174,246 bytes) and "
           "2026-07-28 (181,474 bytes), each pinned by its sha256 at its tag. Downloading them is the user's yes."),
    base=_SPEC_REPO + "/tree/2026-07-28/schema",
    version="the tags 2025-06-18, 2025-11-25 and 2026-07-28",
    auth="none: public files",
    limits="none",
    costs="free: MIT (2025's tags), Apache-2.0 and MIT (2026-07-28's)",
    links=(Link("The schema files", _SPEC_REPO + "/tree/2026-07-28/schema", "reference"),
           Link("Its licence", _SPEC_REPO + "/blob/2026-07-28/LICENSE", "terms")),
    areas=(Area("schema.json", "each revision's JSON Schema of every message", _SPEC_REPO + "/tree/2026-07-28/schema"),),
    calls=(Call("GET schema/<revision>/schema.json", "one revision's schema", "schema.json"),),
    verified=VERIFIED,
)

TOOLS_API = Api(
    name=TOOLS, maker="Astral (uv); the OpenJS Foundation (Node.js and npm)", kind="command",
    about=("What the Catalogue installs its servers with: uv for the Python ones (an environment of their own, "
           "--no-build) and a private Node.js 24 with its npm for the Node.js ones (--ignore-scripts, their lock "
           "kept). Neither archive is pinned in this release, so the Catalogue's installs wait for that."),
    base="the plugin's folder (runtimes/uv, runtimes/node)",
    version="not pinned yet",
    auth="none",
    limits="none",
    costs="free: MIT or Apache-2.0 (uv), MIT (Node.js, npm)",
    links=(Link("uv's documentation", "https://docs.astral.sh/uv/", "docs"),
           Link("npm install", "https://docs.npmjs.com/cli/commands/npm-install", "reference"),
           Link("npm ci", "https://docs.npmjs.com/cli/commands/npm-ci", "reference")),
    areas=(Area("uv pip install", "a wheel into an environment", "https://docs.astral.sh/uv/pip/packages/",
                covered="--no-build, the wheel checked against its pinned sum first"),
           Area("npm install and npm ci", "a pinned package, and a repair from its lock",
                "https://docs.npmjs.com/cli/commands/npm-ci",
                covered="--ignore-scripts --no-audit --no-fund in every command")),
    calls=(Call("uv pip install --no-build WHEEL", "a Python server's wheel", "uv pip install",
                used="Install… of git and time"),
           Call("npm install --ignore-scripts PACKAGE@VERSION", "a Node.js server", "npm install and npm ci",
                used="Install… of filesystem and memory"),
           Call("npm ci --ignore-scripts", "the same tree again, from the kept lock", "npm install and npm ci",
                used="a reinstall")),
    verified=VERIFIED,
)

ODR_API = Api(
    name=ODR, maker="Microsoft", kind="system",
    about=("Windows' own registry of MCP servers for agents, a preview: the plugin looks for its service's registry "
           "key and its odr.exe, and says what it found. It lists none of its connectors and registers nothing."),
    base="McpManagementService and %SystemRoot%\\System32\\odr.exe",
    version="a preview",
    auth="Windows'",
    limits="none",
    costs="part of Windows",
    links=(Link("MCP on Windows", "https://learn.microsoft.com/windows/ai/mcp/overview", "docs"),),
    areas=(Area("The registry", "MCP servers registered for Windows' agents",
                "https://learn.microsoft.com/windows/ai/mcp/overview",
                covered="its key and its file looked at, nothing more"),),
    calls=(Call("odr.exe", "the registry's command", "The registry"),),
    verified=VERIFIED,
)

APIS = (AGENTS_API, SERVERS_API, REFERENCE_API, SCHEMAS_API, TOOLS_API, ODR_API)
