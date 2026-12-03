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

Artifact pins: existing kit and package digests are retained until independently
verified replacement manifests are available. Refresh and verify pins separately
before claiming a complete dependency refresh.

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
| Authenticated model probes | NOT RUN | |

Record exact PR HEAD, client/daemon versions, redacted logs and PASS/FAIL/BLOCKED.
Offline GitHub CI does not establish runtime compatibility. Keep Draft until
owner confirms PASS. No automated merge.
