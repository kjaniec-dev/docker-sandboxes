# Upgrade gate: Docker Sandboxes 0.55.0

Baseline main: `9c414f1fdaa28387c3ab8cef004f073528a6c153`.
Stable release: [v0.55.0](https://github.com/docker/sbx-releases/releases/tag/v0.55.0), 2026-11-30.
Minimum CLI: 0.55.0 (CVE-2026-136998). Upgrade the daemon as well.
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

## Blocked dependency and context migration

Existing kit and package digests are retained: public OCI registry requests
could not be resolved from the editing environment. No digest is guessed.
The upstream agent-context@2 specification prohibits composing @1 and @2.
Unlike @1, @2 also rejects contentFile. Do not migrate only the local mixins:
first inspect every selected official workload/mixin and migrate the full
compatible set, including the dev context body, together. Keep existing
context delivery and hooks until that succeeds.

On a trusted host with registry access, inspect pinned and candidate kits
with `sbx kit inspect <reference> --json`, verify the manifest digest using
the registry, review credential targets and capability versions, and then
update matching pins consistently. Do not use mutable tags in committed
environment files. Keep this PR draft pending the dependency audit and
native composition/acceptance results.

## Manual macOS smoke — owner only

Back up sandbox-local state and unpushed commits first. From this PR checkout:

```bash
brew upgrade docker/tap/sbx
sbx version --json
sbx daemon restart
sbx mcp ls
./tests/validate.sh
SBX_PROFILE=personal ./tests/smoke.sh claude
SBX_PROFILE=personal ./tests/smoke.sh codex
SBX_PROFILE=personal ./tests/smoke.sh opencode
SBX_PROFILE=personal ./tests/smoke.sh antigravity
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
| CLI and daemon >= 0.55.0, saved settings | PENDING | |
| Native kit inspect and environment plans | PENDING | |
| Five personal and two client smoke runs | PENDING | |
| Vertex and Junie approved destinations, no raw credentials | PENDING | |
| Context7 and sandbox-local Serena, repeated MCP load | PENDING | |
| Worktrees: git status, git rev-parse --git-dir, git rev-parse --git-common-dir, git worktree list, disposable commit | PENDING | |
| Workspace mounts, protected host paths, isolation | PENDING | |
| Opt-in ports, lifecycle, adoption and cleanup | PENDING | |
| Opt-in no-progress and private failure diagnostics | PENDING | |
| Registry digests and context-version composition audit | BLOCKED | Registry access unavailable in editing environment |
| Authenticated model probes | NOT RUN | |

Record exact PR HEAD, client/daemon versions, redacted logs and PASS/FAIL/BLOCKED.
Offline GitHub CI does not establish runtime compatibility. Keep Draft until
owner confirms PASS. No automated merge.
