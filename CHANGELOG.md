# Changelog

## 0.1.3 (2026-12-07)

The T43 verify3's items 2 and 3 (O17 follow-ups; Desktop/planning/logs/2026-12-05/t43/verify3.md). What the plugin
does is unchanged.

- **Each test's own log folder.** tests/conftest.py (`not_this_machine`) gives every test `tmp_path/log` as its log
  folder (LIMINAL_LOG_DIR, pinned by LIMINAL_LOG_PINNED=1: under pytest the library takes an unpinned folder for no
  test's own and writes to one folder for the whole test process, `%TEMP%/liminal-test-log/<pid>`). On liminal-libs
  1.118.0 the calls log is `<log folder>/plugin-mcp/children/calls.log`, and it held 162 lines of earlier tests when
  the token and audit tests began: their "the call is in the calls log" checks (test_tokens.py) held with the test's
  own call never written (V3M2). Now the file holds the test's calls alone. New:
  `test_the_calls_log_a_test_reads_is_its_own` (the log is under the test's folder, holds no call before one is made,
  and the one call made once).
- **What it tells a server of itself is the package's release.** upstream.py's `CLIENT_INFO` (the `clientInfo` of
  its handshake with an upstream server, and of each modern request's `_meta`) takes its version from `__version__`
  (set in `__init__` before its modules are imported), no longer a second copy written by hand that nothing tested.
  Tests: test_contract.py (CLIENT_INFO names pyproject.toml's version), test_upstream_stdio.py (the legacy
  handshake's `clientInfo` and the modern `_meta`'s clientInfo name `__version__`).

## 0.1.2 (2026-12-05)

Its tests read the calls log where liminal-libs keeps it (the T43 verify's blocking 1,
Desktop/planning/logs/2026-12-05/t43/verify.md). liminal-libs 1.118.0 (T43 of D23) writes a protocol plugin's calls
log to `<log folder>/plugin-mcp/children/calls.log` (its `calls_log()`), no longer to `home/logs/calls.log`. What the
plugin does is unchanged; nothing of its own code changed but the release it names.

- tests/test_tokens.py reads the calls log through the plugin's `calls_log()` when the library has it, else
  `home/logs/calls.log` (`calls_log(rig)`): the audit's test (no argument and no known secret on disk) found no file
  on 1.118.0, and the token check (`everything()`) read no calls log at all there. `everything()` now reads the file
  itself, and the token check asserts that what it reads holds the call it made, so a check that reads no calls log
  fails. The tests pass on liminal-libs 1.117.0 and 1.118.0.
- What it tells a server and an agent of itself names this release (`liminal-platform-mcp` 0.1.2).
- Still to do (T45): its page's words of the calls log ("home/logs/calls.log", page.py), its upstream servers' own logs
  (`home/logs`, servers.py), and its Calls tab (`calls_tab`) for the admin alone.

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
