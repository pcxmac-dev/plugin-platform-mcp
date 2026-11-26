# Changelog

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
