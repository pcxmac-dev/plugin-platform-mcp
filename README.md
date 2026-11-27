# plugin-platform-mcp

MCP for Liminal: one MCP server for this machine's AI agents, on the platform's own port (the user, 2026-11-18: "now
i need an MCP plugin for platform, basically a protocol plugin that mediates MCP connections to resources by local AI
agents"). A protocol plugin of the platform's AI plugins, on liminal-libs' `ProtocolPlugin` (1.66.0, plugin API 2.2),
drawn under AI plugins, Protocols (`SECTION = "ai"`, `GROUP = "protocol"`, `order = 530`, `ICON = "mcp"`).

## Who this protects

What an agent gets through its MCP connection is what you grant it on this plugin's page: which servers, tools and
statuses it sees, which calls run at once, which wait for your answer, and which are refused; every call is noted.

It does not stop any program running as you. The platform answers every such program, and through its API a program
can do whatever the page can, answer what waits there and change what is granted included. On Windows every pair of
Liminal's is in your user environment, readable by every program you run. So an agent whose own commands run as you,
without a sandbox that keeps them off this machine's loopback (Pi, Aider, OpenCode and goose for the commands you
allow, Codex with its commands' network on), can do through the platform's API whatever its grants say it may not.
For such an agent the gateway records and advises; it contains nothing. Its grants bind only an agent whose one way to
this machine is its MCP connection. Until a proof of your presence that a program cannot script exists, a signed-in
session is all the platform asks before a decision here: a speed bump. The page says this first.

What it does so as not to widen this:

- No token's text is kept anywhere: a hand-wired token's sha256 and expiry in its agent's entry, a launch token's
  sha256 in memory alone. A hand-wired token is shown once and works 30 days by default (1 to 365).
- Its decisions and every change of its own are asked only from its page (`PAGE_ONLY_HOOKS`); what hands out a token
  only by another plugin through the platform, for that plugin's own agent (`PLUGIN_ONLY_HOOKS`).
- Liminal's plugins reach agents only as their statuses; no other hook of theirs is called through MCP.
- What it keeps is read once, at attach, and used from memory: a pair changed outside the plugin is not used, and its
  page says so.

## What it does

- **The agents' side** (`serve.py`, `revisions.py`): Streamable HTTP with JSON answers only, at
  `127.0.0.1:8775/api/machines/mcp/rpc` (9775 on the Linux platform), each agent by its own bearer token. Both eras:
  2025-11-25 and 2025-06-18 (initialize, a session for each agent, 8 an agent and 64 in all, ended after 30 idle
  minutes, ping) and 2026-07-28 (server/discover, each request's `_meta`, `Mcp-Method` and `Mcp-Name` checked against
  the body, `resultType`, `ttlMs` and `cacheScope: "private"`). An older revision asked for is answered with
  2025-11-25: no harness of the platform's asks for 2025-03-26. GET is 405; DELETE ends a session; a notification is
  202 with no body.
- **What an agent is shown** (`policy.py`): what it was granted, in a fixed order; a new agent is granted nothing.
  Liminal's plugins' statuses per plugin (on or off), the Connections picture, each server's tools by its rule (allow,
  ask, ask twice, deny) with 64 tools of it at most taken otherwise, its resources and prompts (on or off). A tool's
  annotations only suggest a rule. Tools are named `<origin>__<tool>`, 128 characters at most.
- **Asking you**: a call whose rule asks waits on the page, 50 s by default (10 to 600), 4 for one agent and 16 in
  all; allowed once, for its session (10 minutes at most) or denied; ask twice is confirmed again with its exact
  arguments, in the gateway's own words. A call is dropped once its agent hangs up, cancels or its hold runs out, and a
  dropped call never runs. A refusal comes back as a tool result with `isError`, in words.
- **Liminal's plugins** (`platform_status.py`): each attached machine plugin's status as
  `liminal://platform/<plugin>/status` and `platform__<plugin>__status`, asked through the platform; never a protocol
  plugin's status, its own included.
- **The servers it holds** (`servers.py`, `holding.py`, `upstream.py`), 16 at most: a command, asked twice (its
  second confirmation shows it whole, one word a line, and names a launcher that fetches code at each start), run as
  its own windowless child (`children.Piped`) with a clean environment, started only when an allowed call needs it (its
  start outside the holder's lock, so a server slow to answer holds up only its own callers) and stopped after 10
  idle minutes; or an address, asked twice and plain http once more, refused at Liminal's app ports, a
  port WSL's relay holds, loopback, link-local, metadata and this machine's own addresses, resolved and checked at each
  connection and pinned to the checked address, no redirect followed, no OAuth. Each in its protocol (legacy, auto,
  2026-07-28); its lists paged within their bounds (256 of each, a definition of 64 KiB, a catalogue of 1 MiB); every
  definition shown only once you approved it by its digest, hidden again when it changes; an upstream's instructions
  dropped; a server's own requests refused but ping.
- **The Catalogue** (`catalogue.py`): git, time, filesystem and memory, MCP's reference servers at servers v2.5.0,
  pinned by their sums, each installed only on a click with its size, hosts and licence said first. The git server
  always gets `--repository`; the filesystem server `--confine-roots` and every `.git` its folders hold read-only (found
  again at each start, nested repositories and a held git server's own among them), and its calls with a `.git` path
  segment, a short name like `GIT~1`, a trailing dot or space or a stream are refused; one agent granted both over one
  repository (by a rule, a tool or resources) is warned twice; the memory server is one agent's, with a file of its
  own (`home/memory/<agent>.jsonl`, outside every server's folder, so no Uninstall removes it). No fetch server.
- **The bridge** (`bridge.py`): for agents that start only stdio servers. The standard library alone; run as
  `python -I -S bridge.py --port 8775`; its token from `LIMINAL_MCP_TOKEN`; no proxy, no redirect, 127.0.0.1 alone;
  four requests in flight at most.
- **The audit**: the last 500 calls in memory (their arguments masked and cut at 200 characters), one line each in
  `home/logs/calls.log` without arguments, and a row of the platform's traffic: `agent:<name>` to `mcp`. The frame also
  draws each `/api` request as a program reaching the platform, so an agent's request is drawn twice.

Kept through the login: `LIMINAL_AI_MCP_CLIENTS`, `LIMINAL_AI_MCP_AGENT_<A>_GRANTS`, `LIMINAL_AI_MCP_SERVERS`,
`LIMINAL_AI_MCP_SERVER_<S>`, `LIMINAL_AI_MCP_SERVER_<S>_APPROVED` and `LIMINAL_AI_MCP_SERVER_<S>_SECRET_<N>`, each
under 30,000 characters. On Windows every one is in every program's environment block, about 80 KB at the caps. On
Linux they last until the Linux platform starts again.

## Its hooks

The protocol base's (`present`, `status`, `refresh`, `rpc`, `clients`, `pending`, `calls`, `client_offer`,
`add_client`, `forget_client`, `grant`, `token_once`, `revoke`, `waiting_call`, `decide`, `ensure_client`,
`launch_token`, `end_launch`) and its own: `servers`, `server_tools`, `add_command`, `add_address`, `change_server`,
`remove_server`, `set_secret`, `forget_secret`, `look_tools`, `approve_tools`, `start_server`, `stop_server`,
`catalogue`, `install_server` (a job), `uninstall_server`, and its tabs' `calls_tab`, `tools_tab`, `catalogue_tab`.

## From the command line

    python -m plugin_platform_mcp status | clients | servers | calls | offer NAME

Reads alone; no token is ever printed.

## Left out of this version

- Liminal's plugins' hooks as tools: they wait until plugins declare which reads reach other hosts or start programs,
  and which changes suit an agent.
- A proof of your presence that a program cannot script, and with it the confirmation of kept grants at each start.
- OAuth to remote servers; HTTP+SSE (2024-11-05) servers; server-sent events toward agents; relaying elicitation,
  sampling or roots; resource templates and subscriptions; the registry's search; Windows' On-device Agent Registry
  beyond looking for it; stronger containment (Docker, MXC, bubblewrap); the Tasks extension; an endpoint for the
  charts or the integrator.
- The Catalogue's installs: no copy of uv and no Node.js 24 is pinned in this release (their archives' sums were not
  read before the build), so Install… is refused in words until they are.
- Interop tests against the official MCP SDK (the user, 2026-11-25: "stand-ins and the published schemas only"). The
  schemas themselves are not kept beside the tests yet: downloading them is the user's yes.

## Not yet confirmed by a real run

- That the platform's route hands `rpc` its headers and `gone()` as written here (liminal-platform 0.34.0).
- One agent through the bridge and one over HTTP, of each harness wired to it; goose's MCP client's revision and the
  environment it gives a stdio server, which no check has read.
- A command's server started as `children.Piped` on Windows and on Linux, and its idle stop.
- The pinned HTTP connection to a remote server, its TLS name kept.
- What `odr.exe` and McpManagementService are on this PC.

## Tests

Stand-ins only: no process, no socket, no name lookup (the library's guard, made autouse). A stand-in platform, login,
asker, clock, child, transport, resolver and socket table. Run from the repository's root:

    python -m pytest -q
