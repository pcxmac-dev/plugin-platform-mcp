# Changelog

## 0.1.1 (2026-11-27)

The review of item 14 (plugins-os-ai P3-2 to P3-4): the servers it holds, in the order their callers meet.

- **A start holds no lock**: a server's start (its child, its handshake of up to 30 s, an address's name resolved)
  ran inside the holder's lock, which every agent's `tools/list` and `tools/call` and the page's Servers table wait
  on; one remote server that did not answer its handshake held them all up. It is now marked under the lock, made
  outside it and kept under it. A second caller for the same server waits for that start and shares what it made or
  its error. A server stopped, changed or removed while it starts (and every start under way when the platform
  stops) is ended, never kept. The Servers table says "starting", with Stop.
- **The reaper, a change and a removal never race a call**: the reaper finds a server idle and takes it in one hold
  of the lock, so a call that has just taken it keeps it; a removal forgets the definition before it stops the
  server, so a call in between is refused and nothing is left running; a change keeps the new definition before it
  stops, so a call in between never starts the old one.
- **An agent's memory stays**: the memory server's file is `home/memory/<agent>.jsonl`, outside `home/servers/`.
  The Catalogue names that server "memory", and its Uninstall removed `home/servers/memory`, every agent's graph with
  it (not reachable yet: the Catalogue's installs are refused until uv and Node.js are pinned).
- What it tells a server and an agent of itself names this release (`liminal-platform-mcp` 0.1.1).
- Tests: `tests/test_holding_order.py` (each race driven by its order: a stand-in handshake that waits for the
  test's word, and a call put between the holder's own steps); `tests/test_catalogue.py`, Uninstall of a server
  named "memory".

## 0.1.0 (2026-11-26)

The first release: one MCP server for this machine's AI agents, on the platform's own port (the user, 2026-11-18: "now
i need an MCP plugin for platform, basically a protocol plugin that mediates MCP connections to resources by local AI
agents"; 2026-11-25, their tenth answer: the plan's defaults). A protocol plugin on liminal-libs 1.66.0's AI bases
(`ProtocolPlugin`, plugin API 2.2), `SECTION = "ai"`, `GROUP = "protocol"`, `order = 530`, `ICON = "mcp"`.

- **Both eras toward the agents**: 2025-11-25 and 2025-06-18 (initialize, sessions bound to their agent, ping) and
  2026-07-28 (server/discover, each request's `_meta`, its headers checked against its body), on Streamable HTTP with
  JSON answers only, each agent by its own bearer token.
- **Granted per agent**, nothing by default: Liminal's plugins' statuses (read only, per plugin, never a protocol
  plugin's), the Connections picture, each held server's tools by its rule and a tool's own exception, its resources
  and prompts. A call whose rule asks waits for your answer on the page and is dropped once its agent is gone.
- **The servers it holds**: commands, asked twice and run as its own windowless children with a clean environment;
  addresses, asked twice (plain http once more), checked at each connection and pinned. Every definition shown only as
  approved by its digest; an upstream's instructions dropped.
- **The Catalogue**: git, time, filesystem and memory pinned with their guards; their installs refused in words while
  no uv and no Node.js 24 are pinned.
- **The bridge**, the standard library alone, for agents that start only stdio servers.
- **Its page**: "Who this protects" first, its agents, the calls waiting for you, its servers; its Calls, Tools and
  Catalogue tabs; its API cards; its NEEDS row in the getattr idiom.
- No test against the official MCP SDK (the user's eleventh answer): stand-ins only.
