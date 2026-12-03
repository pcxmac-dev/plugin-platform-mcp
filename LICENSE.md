# Licence

What you may do with this repository's code, and what the parts of it that are not Liminal's ask of you.

## This repository's code

Everything in this repository that Liminal's authors wrote (its code, tests, test data and documents: all of it but
what the next section names) is under the BSD Zero Clause License (0BSD, SPDX `0BSD`). Its full text is in
[LICENSE](LICENSE). In short: you may use, copy, change and pass it on for any purpose, with or without a fee, with no
conditions at all, not even keeping a notice. It comes with no warranty of any kind.

The copyright holder may release future versions under a stricter licence. Every version already released stays under
0BSD for good: what you have under 0BSD, you keep under 0BSD. Contributions from outside are accepted only under 0BSD,
on terms that keep that freedom for the holder.

## Third-party parts in this repository

None.

The plugin names its icon (`mcp`, MCP's mark); the drawing is in liminal-libs' `icons.js`, not here, and liminal-libs'
LICENSE.md says what applies to makers' marks drawn as icons (each maker's trademark rules: a mark names the product and
implies no endorsement).

## Dependencies (installed, not included)

What pip installs with this package. None of it is in this repository.

- **liminal-libs** (`>=1.66.0`, pcxmac-dev/liminal-libs): Liminal's own library, under 0BSD (decision D21). Its own
  dependencies and their licences are listed in its LICENSE.md.

For the tests only (the `dev` extra, never installed with the plugin): pytest (MIT). The CI workflow
(`.github/workflows/ci.yml`) runs on GitHub with GitHub's `actions/checkout` and `actions/setup-python` (both MIT):
build-time only, never shipped.

All of these are notice-only at most: whoever redistributes one of them keeps its licence and copyright notices with it.
None asks more than that.

## Software and services it drives

- **MCP's reference servers**, offered in the plugin's Catalogue, each installed only on your click after its size,
  hosts and licence are shown and accepted (`accept_licence`): `mcp-server-git` 2026.11.18 (MIT), `mcp-server-time`
  2026.11.18, `@modelcontextprotocol/server-filesystem` 2.4.0 and `@modelcontextprotocol/server-memory` 2.2.1 (the
  servers repository's LICENSE: Apache-2.0 for new or relicensed parts, MIT for the rest). Their own dependencies are
  not pinned here and are resolved by uv or npm on the day: UNKNOWN (to check).
- **uv** (MIT or Apache-2.0) and **Node.js 24** (MIT, and the licences its LICENSE file names), which the Catalogue
  installs the servers with. This release pins neither, so Install is refused in words until one does.
- **The AI agents** that connect to its gateway (Pi, OpenCode, Aider, goose, Codex and others): each is its own plugin,
  with its own LICENSE.md.

None of this is in this repository or shipped by Liminal. You install each program (or the plugin installs it on your
click, from its maker's own servers) and you accept its licence or terms yourself. Liminal runs it as a separate program
and talks to it over its command line, its API or its files, so its licence places no condition on Liminal's code.
Conditions would apply only to whoever passes that software itself on to others, for example in an installer or a disk
image.

Liminal's master licence summary: https://github.com/pcxmac-dev/liminal/blob/main/LICENSES.md
