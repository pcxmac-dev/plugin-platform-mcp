"""The plugin from the command line, reads alone (the platform's page asks the same hooks):

    python -m plugin_platform_mcp status
    python -m plugin_platform_mcp clients
    python -m plugin_platform_mcp servers
    python -m plugin_platform_mcp calls
    python -m plugin_platform_mcp offer NAME

`status` prints its Main as the page reads it (JSON), exiting 1 when it is not valid; `clients`, `servers` and `calls`
its agents, the servers it holds and the calls noted since it started (none, from a command line); `offer NAME` how
the agent NAME is wired to it (the bridge's command, the route's address and header). Nothing is changed, nothing is
started, and no token is ever printed: a token is shown once on its page alone."""
from __future__ import annotations

import json
import sys

from . import MACHINE, page

USAGE = "python -m plugin_platform_mcp status | clients | servers | calls | offer NAME"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    what, rest = (argv[0], argv[1:]) if argv else ("status", [])
    m = MACHINE
    if what == "status" and not rest:
        said = m.status()
        print(json.dumps(said, indent=1, ensure_ascii=False))
        return 0 if said.get("valid") else 1
    if what in ("clients", "servers", "calls") and not rest:
        print(json.dumps(getattr(m, what)(), indent=1, ensure_ascii=False))
        return 0
    if what == "offer" and len(rest) == 1:
        print(json.dumps({**page.offer(m, rest[0]), "agent": rest[0], "variable": m.token_variable}, indent=1,
                         ensure_ascii=False))
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
