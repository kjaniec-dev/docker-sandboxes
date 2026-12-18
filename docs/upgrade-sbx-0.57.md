# Upgrade gate: Docker Sandboxes 0.57.0

Upstream: [stable v0.57.0](https://github.com/docker/sbx-releases/releases/tag/v0.57.0)
(2026-12-16, release-repository tag commit `407b699`).
The minimum CLI is stable 0.57.0. Keep the [0.56 acceptance matrix](upgrade-sbx-0.56.md)
and [0.55 security migration](upgrade-sbx-0.55.md). No agent, toolchain or kit pins,
workload/mixin capabilities, host grants, or credential bindings are changed here.

## Owner-only upgrade

Back up sandbox-local files and unpushed work; record the current inventory, stop
active jobs and coordinate the daemon restart. If you have been using
`SBX_NO_TELEMETRY`, save the equivalent persistent setting **before upgrading**
where possible. Remove obsolete exports from your own shell configuration and
unset the variable in the current shell. Only owners who want telemetry disabled
should run the setting command; neither launchers nor CI change host settings.

```bash
unset SBX_NO_TELEMETRY
sbx settings set telemetry.disabled true
sbx daemon restart
sbx settings get telemetry.disabled
```

If already upgraded and CLI calls fail, follow the upstream opt-out migration above.
Do not reset host configuration or enable telemetry to bypass an error.

SBX now refuses new mounts overlapping its credentials bindings directory, including
read-only and ancestor mounts (for example all of `~/.config` on a default host).
The tracked environment files use the repository workspace and native kits; do not
add broad mounts to work around this restriction. Review machine-local personal/client
overlays and workspace locations separately. The client Vertex flow uses the
host-side custom secret command rather than mounting ADC. Keep this boundary,
and the existing HTTPS-only, browser and SSH policies.

The release also improves registry credential proxy isolation, MCP protocol and
OAuth recovery, source-kit builds and local lifecycle/network handling. They do
not require new repository grants or custom protocol code. Kits are already v3;
cloud compute sizes and other cloud-only changes are out of scope.

## Manual macOS smoke: PENDING / NOT RUN

Owner only. Use a clean, trusted checkout outside agent workspaces, with Context7
already registered, client overlay configured, credentials available only for
approved model requests, and prior security settings preserved. Do not execute
this runtime matrix on GitHub-hosted runners.

```bash
git fetch origin feat/sbx-0.57-migration
git switch --detach FETCH_HEAD
git rev-parse HEAD
sbx version --json
sbx ls --json
brew upgrade docker/tap/sbx
sbx version --json
sbx settings get secret.allowPlaintextHTTP
sbx settings get browser.enabled
sbx settings get ssh.agentForwardingEnabled
sbx daemon restart
sbx version --json
sbx ls --json
./tests/validate.sh
```

Compare inventory and verify backed-up data before continuing. The plaintext setting
must be `none`; browser and SSH forwarding must be disabled for the applicable kits.
Stop on any error, unexpected permission change, or data loss.

```bash
# Infrastructure, lifecycle, Context7 and authenticated model requests.
# Only run authenticated tests when approved credentials are configured.
for agent in claude codex opencode junie; do
  SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh "$agent" || break
done
# Only after owner reviews Antigravity HTTP egress / ACP:
SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh antigravity
# Set ANTHROPIC_VERTEX_PROJECT_ID and CLOUD_ML_REGION for client Claude first.
for agent in claude copilot; do
  SBX_PROFILE=client SBX_SMOKE_MODEL=1 ./tests/smoke.sh "$agent" || break
done
SBX_PROFILE=personal SBX_AUTO_PORTS=1 SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh codex
SBX_PROFILE=personal SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh claude
SBX_PROFILE=personal SBX_DOTNET=1 SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh codex
python3 bin/sbx-status.py doctor
```

For infrastructure without model auth, omit `SBX_SMOKE_MODEL=1` and mark the
model gate NOT RUN. Preserve each printed log directory, redact sensitive data.
Keep the additional cache, volume, port and identity checks in the 0.56 guide.

For the linked-worktree launcher check, use a disposable Git repository:

```bash
candidate="$(pwd -P)"
project="$(mktemp -d)"
git -C "$project" init -q
printf '.worktrees/\n' > "$project/.gitignore"
git -C "$project" add .gitignore
git -C "$project" -c user.name=Smoke -c user.email=smoke@example.invalid -c commit.gpgsign=false commit -qm smoke
git -C "$project" worktree add -b smoke-worktree .worktrees/verify
(cd "$project/.worktrees/verify" && SBX_PROFILE=personal SBX_GIT_AUDIT=strict "$candidate/bin/sbx-dev" codex)
```

Verify the agent starts in the selected worktree, shares the intended project
workspace, and sees no unapproved host paths; exit and use `sbx ls` to identify
and remove only the disposable sandbox. Review local overlay mount definitions;
do not deliberately expose real credential directories to a running agent as
a negative test. If testing mount rejection, use a disposable non-secret fixture
in an isolated host configuration; otherwise record it NOT TESTED. Test MCP OAuth
recovery only with an approved test server, not by disrupting production credentials.

| Gate | Result | Evidence |
| --- | --- | --- |
| Exact HEAD, client and daemon >=0.57.0, inventory/data preserved | PENDING | |
| Telemetry migration, if previously opted out | PENDING | |
| Native kits and seven environment plans | PENDING | |
| Seven personal/client infrastructure and lifecycle checks | PENDING | |
| Authenticated models, Vertex and Junie secret isolation | PENDING | |
| Context7, optional approved MCP OAuth/identity checks | PENDING | |
| Worktrees, workspace and local overlay mount review, host settings | PENDING | |
| Protected mount rejection with safe fixture | PENDING | |
| Opt-in cache, ports, .NET, native status and 0.56 checklist | PENDING | |
| Owner acceptance on exact HEAD | PENDING | |

Do not mark ready for merge before the owner confirms PASS on exact HEAD.
Offline GitHub CI does not validate real SBX behavior.
