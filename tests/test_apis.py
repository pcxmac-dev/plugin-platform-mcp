"""Its API cards (liminal_libs.sources.apis): sound, every address an https one, every call's area one of its card's,
the agents' side naming the calls it answers and those it does not, nothing of the official SDK named as used."""
from __future__ import annotations

from liminal_libs.sources import apis

import plugin_platform_mcp as module
from plugin_platform_mcp.apis import AGENTS_API, APIS


def test_its_cards_are_sound():
    assert apis.problems(module.MACHINE.apis) == []
    names = [a.name for a in APIS]
    assert names == ["Model Context Protocol, agents' side", "Model Context Protocol, servers' side",
                     "MCP reference servers", "MCP specification's schema files", "uv, and Node.js and npm",
                     "Windows On-device Agent Registry"]
    for card in APIS:
        areas = {a.name for a in card.areas}
        assert all(c.area in areas for c in card.calls), card.name
        assert all(apis.is_https(link.url) for link in card.links), card.name


def test_the_agents_side_says_what_it_answers_and_what_it_does_not():
    used = {c.name for c in AGENTS_API.calls if c.used}
    assert {"initialize", "server/discover", "tools/call", "resources/read", "prompts/get"} <= used
    unused = {c.name for c in AGENTS_API.calls if not c.used}
    assert {"subscriptions/listen", "logging/setLevel", "completion/complete"} <= unused
    assert "SDK" not in " ".join(a.name for a in APIS)
