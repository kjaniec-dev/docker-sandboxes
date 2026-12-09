# Upgrade gate: Docker Sandboxes 0.55.2

Baseline main: `9c414f1fdaa28387c3ab8cef004f073528a6c153`.
Stable release: [v0.55.0](https://github.com/docker/sbx-releases/releases/tag/v0.55.0), 2026-11-30.
Minimum CLI: 0.55.2. The 0.55.0 security fixes (CVE-2026-136998) remain required.
[Stable 0.55.2](https://github.com/docker/sbx-releases/releases/tag/v0.55.2), 2026-12-08,
fixes sandbox removal on daemon restart when legacy network allocations collide with saved subnets.
It also allows cdn.alpinelinux.org under the default Balanced policy for Alpine 3.25.
No repository network policy expansion is necessary. Back up sandbox-local state before upgrade;
verify the installed CLI and daemon are both at least 0.55.2 before a deliberate restart.
Record sandbox inventory (`sbx ls --json`) before and after restart and verify existing
sandbox identities and data survive. Do not reproduce the collision on valuable sandboxes.
See [upstream release notes](https://docs.docker.com/ai/sandboxes/release-notes/).

## Migration

Before upgrading, review existing host overrides. SBX no longer reads the
following variables; persist only the settings you actually rely on using
`sbx settings set <key> <value>`. Do not automatically change global policy.

| Previous variable suffix (DOCKER_SANDBOXES_) | Setting |
| --- | --- |
| CLIPBOARD_IMAGE_PASTE | clipboard.imagePaste |
| KIT_ALLOWED_SOURCES | kit.allowedSources |
| KIT_ALLOW_LOCAL | kit.allowLocalKits |
| KIT_IGNORE_TLOG | kit.ignoreTransparencyLog |
| KIT_REQUIRE_SIGNATURE | kit.requireSignature |
| KIT_TRUSTED_SIGNERS | kit.trustedSigners |
| MODEL_PROVIDERS | model.providers |
| SSH_AUTO_CREATE | ssh.autoCreate |
| SSH_DEFAULT_AGENT | ssh.defaultAgent |
| SSH_DEFAULT_TEMPLATE | ssh.defaultTemplate |
| SSH_WORKSPACE_ROOT | ssh.workspaceRoot |

Preserve any stricter administrator policy; never disable signature checks or
expand credential destinations to make a test pass. Review existing third-party
kit approvals. Credential injection now requires approved destinations.
Verify Vertex and Junie substitution with native secrets, never mount host ADC
or forward raw tokens. If an environment does not own an existing sandbox,
use interactive native adoption only after confirming its identity.

Keep existing worktree architecture. Optional clone.originFromSource is a
separate opt-in host setting, not a fix for external worktree metadata.
Do not enable legacy TCP transport or broaden protected host mounts.

## Feature integration

- Explicit local Authorization header bindings for Vertex and Junie; existing
  secrets need manual migration by placeholder, preserving scope and approved
  hosts. See [Vertex](client-vertex.md) and [README](../README.md).
- `SBX_NO_PROGRESS=1` suppresses progress during native agent attachment
  (`run` and `env exec`); provisioning and approval prompts remain visible.
- `SBX_SMOKE_DAEMON_LOGS=1` collects up to 200 daemon log lines on smoke
  failure in a private local file. Review/redact before sharing; output may
  contain unrelated projects. No collection on success or by default.

```bash
sbx df --verbose
sbx template prune --dry-run
sbx daemon logs --tail 200
SBX_NO_PROGRESS=1 codex-sbx
SBX_SMOKE_DAEMON_LOGS=1 SBX_PROFILE=personal ./tests/smoke.sh codex
```

Pruning is manual only. Clone origin and guest page size remain opt-in native
settings/flags, not defaults; existing worktrees and sandbox identities are unchanged.
`sbx rm` and `sbx env rm` require a stopped sandbox or explicit force; the smoke
already uses force only for its disposable, ownership-checked sandbox. Verify
that a mismatched environment does not get silently adopted and that overlapping
port bindings fail without affecting other sandboxes.

## Dependency and permission audit (2026-12-04)

Registry manifests were retrieved on GitHub-hosted CI; each SHA-256 was
computed from the exact returned manifest bytes and compared to the registry
digest. [Manifest audit](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/47325681885)
and [descriptor comparison](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/47326110431)
are read-only evidence. They did not execute the kits or build images.
The comparison covers advertised capabilities and selected security-related
config fields, not every possible runtime behavior or transitive dependency.

| Dependency | Existing | Candidate / decision |
| --- | --- | --- |
| Claude (both profiles) | 2.1.329 | PIN 2.1.335: requires browser.enabled=false |
| Codex | 0.171.0 | PIN 0.174.0: requires browser.enabled=false and ssh.agentForwardingEnabled=false |
| OpenCode | 2.3.2 | PIN 2.4.4: requires browser.enabled=false |
| Antigravity | 1.0.0 | PIN 1.5.23: explicit approval of changed HTTP egress and ACP required; context smoke pending |
| Junie | 26.9.21 | PIN current verified 26.9.21 digest; provenance of same-tag rebuild still unverified |
| Copilot | 1.0.114 | PIN 1.0.120: no differences in audited capability summary |
| Node 24, Go 1.27, Debian trixie-slim | prior digests | PIN updated registry digests; same major/base tags |
| shell-docker template | existing digest | unchanged; confirmed current tag digest |
| uv | 0.13.9 | PIN 0.13.12; per-architecture release asset SHA-256 |
| yq | 4.54.3 | same version; add per-architecture release asset SHA-256 |
| gopls | 0.23.0 | PIN 0.24.0; Go module integrity |
| pnpm/corepack/dlv/golangci-lint and other tools | existing | no blanket major-version or unaudited dependency upgrade |

Yq and uv release asset hashes come from the GitHub release API for
[v4.54.3](https://github.com/mikefarah/yq/releases/tag/v4.54.3) and
[0.13.12](https://github.com/astral-sh/uv/releases/tag/0.13.12). Both downloads
now fail the image build on a SHA-256 mismatch before execution/extraction.
Other downloads (JDK, Maven, Gradle) are unchanged; their checksums have not
been independently refreshed. Offline CI does not build the shared dev kit.

All six latest audited agent kit digests are now pinned. Optional does not
imply disabled. The launcher and smoke preflight reject enabled or unreadable
host access settings for the affected kits; they never change global settings.
The official manifest audit also found
Junie still declares context @1 only; several other kits advertise both
versions as optional. The
[agent-context@2 specification](https://github.com/docker/sandbox-kit-spec/blob/main/docs/spec/capabilities/com.docker.sandbox/agent-context%402.md)
forbids selecting @1 and @2 together and disallows contentFile for @2.
Do not migrate the shared dev or Vertex mixin to @2 in isolation.
Preserve existing context delivery and hooks until a compatible complete
set and runtime selection are confirmed.

## Host capability migration — owner only

The new Claude, Codex, OpenCode and Antigravity kits declare optional host URL opening.
Codex also declares unrestricted runtime SSH agent forwarding. Both host switches
are enabled by default in SBX. Before testing, review their host-wide impact and
explicitly disable them if acceptable:

```bash
sbx settings get browser.enabled
sbx settings get ssh.agentForwardingEnabled
sbx settings set browser.enabled false
sbx settings set ssh.agentForwardingEnabled false
sbx daemon restart
```

This can affect browser-based OAuth, Git-over-SSH and SSH commit signing in other
sandboxes. Use approved alternative authentication; do not silently re-enable
these switches. The preflight checks CLI setting values, not the live daemon or
effective capability grants: verify after restart and keep settings disabled while
these kits run. Direct native SBX commands bypass the repository preflight.
Do not treat the check as a replacement for SBX enforcement.

Antigravity 1.5.23 adds HTTP destinations `deb.debian.org:80` and `dhi.io:80`,
optional ACP and a changed context profile. Review the native plan and explicitly
accept the additional network/ACP declaration before running:
`SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 agy-sbx`. The flag acknowledges the audited
delta; it does not change policy or override organization restrictions. If this
is not acceptable, do not launch the updated Antigravity kit or merge this PR.
Inspect and verify the exact Junie digest and same-tag rebuild provenance.

## Manual macOS smoke — owner only

Back up sandbox-local state and unpushed commits first. From this PR checkout:

```bash
brew upgrade docker/tap/sbx
sbx version --json
sbx ls --json  # save inventory before restart
sbx daemon restart
sbx version --json
sbx ls --json  # compare identities and verify existing data
sbx mcp ls
./tests/validate.sh
SBX_PROFILE=personal ./tests/smoke.sh claude
SBX_PROFILE=personal ./tests/smoke.sh codex
SBX_PROFILE=personal ./tests/smoke.sh opencode
SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 SBX_PROFILE=personal ./tests/smoke.sh antigravity
SBX_PROFILE=personal ./tests/smoke.sh junie
SBX_PROFILE=client ./tests/smoke.sh copilot
SBX_PROFILE=client ./tests/smoke.sh claude
SBX_PROFILE=personal SBX_AUTO_PORTS=1 ./tests/smoke.sh codex
```

With owner-approved credentials and model usage, additionally run:

```bash
SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh claude
SBX_PROFILE=client SBX_SMOKE_MODEL=1 ./tests/smoke.sh claude
```

**Manual macOS smoke: PENDING / NOT RUN**

| Gate | Result | Evidence |
| --- | --- | --- |
| CLI and daemon >= 0.55.2, saved settings | PENDING | |
| Existing sandbox inventory and data survive daemon restart | PENDING | |
| Native kit inspect and environment plans | PENDING | |
| Five personal and two client smoke runs | PENDING | |
| Vertex and Junie approved destinations, no raw credentials | PENDING | |
| Context7 and sandbox-local Serena, repeated MCP load | PENDING | |
| Worktrees: git status, git rev-parse --git-dir, git rev-parse --git-common-dir, git worktree list, disposable commit | PENDING | |
| Workspace mounts, protected host paths, isolation | PENDING | |
| Opt-in ports, lifecycle, adoption and cleanup | PENDING | |
| Opt-in no-progress and private failure diagnostics | PENDING | |
| Registry digest and descriptor audit | PASS (static) | Six agent kit and base image pins refreshed |
| Effective host browser/SSH isolation after daemon restart | PENDING | Verify actual grants, not only settings |
| Antigravity network/ACP review and context | PENDING | Explicit owner acknowledgement required |
| Junie same-tag rebuild provenance and native model auth | PENDING | |
| Context @2 migration | BLOCKED | Junie @1; selection compatibility not established |
| Authenticated model probes | NOT RUN | |

Record exact PR HEAD, client/daemon versions, redacted logs and PASS/FAIL/BLOCKED.
Offline GitHub CI does not establish runtime compatibility. Keep Draft until
owner confirms PASS. No automated merge.
