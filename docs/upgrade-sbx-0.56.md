# Upgrade gate: Docker Sandboxes 0.56.0

Upstream: [v0.56.0](https://github.com/docker/sbx-releases/releases/tag/v0.56.0).
Keep the [0.55 security migration](upgrade-sbx-0.55.md) and its host access checks.
The floor is stable 0.56.0. Back up sandbox-local files and unpushed work before upgrading.
Keep HTTPS-only injection: `secret.allowPlaintextHTTP=none`; the launcher refuses other
values and never changes this or other global settings. Explicitly bind custom secrets
to the approved Authorization header as described in the 0.55 guide. Do not work around
new HTTP 403 responses by widening the binding or enabling HTTP injection.

## Persistent build cache (opt-in)

```bash
SBX_PERSISTENT_CACHE=1 codex-sbx
SBX_PERSISTENT_CACHE=1 SBX_AUTO_PORTS=1 claude-sbx
```

The V3 mixin declares a guest block volume at `/home/agent/.sbx-build-cache` (8g
capacity, allocated as data is written). The launcher adds a separate `-cache`
name suffix after `-ports`, maintaining the existing agent, profile and canonical
workspace identity. It does not attach a host directory or add network permissions.
The environment redirects Go build/module, npm, uv and pip caches there. For
pnpm, Maven or Gradle's project cache, tools can be directed there explicitly:

```bash
pnpm install --store-dir /home/agent/.sbx-build-cache/pnpm
mvn -Dmaven.repo.local=/home/agent/.sbx-build-cache/maven verify
gradle --project-cache-dir /home/agent/.sbx-build-cache/gradle-project build
```

Do not redirect all of GRADLE_USER_HOME, ~/.m2, HOME, agent configuration, credentials
or executable installation directories into this volume. Caches are untrusted
sandbox-local data, not a clean security boundary or trusted shared artifact cache.
Do not reuse them between unrelated trust contexts. To switch trust contexts, delete
the exact retained volumes after backup or use a different sandbox identity.
Turning the flag off returns to the original sandbox; it does not migrate or erase
the cache. Changes in kit composition require recreation, not deprecated kit add.

## Removal and retained volumes

0.56 retains **all** local kit block volumes after sandbox removal, not just this
mixin (some agent session volumes are also retained). Recreating the same name can
reattach them. Ordinary container filesystem data still disappears on removal.
Removing a sandbox is no longer a guaranteed full data reset. Deletion is deliberate,
per volume; there is no automatic broad prune or force.

```bash
# Replace with the exact sandbox name from sbx ls.
NAME='your-exact-sandbox-name'
python3 bin/sbx-status.py volumes "$NAME"
# Back up needed files before removing a sandbox; confirm the name in native sbx.
sbx rm "$NAME"
python3 bin/sbx-status.py volumes "$NAME"
# Review the returned path and name; replace only with the intended volume.
VOLUME='exact-retained-volume-name'
python3 bin/sbx-status.py volume-remove "$NAME" "$VOLUME" --confirm "$NAME"
python3 bin/sbx-status.py volumes "$NAME"
```

The guard requires an absent sandbox, exact membership in its retained-volume list,
a matching confirmation and native removal success. No wildcard, forced removal or
bulk deletion. Avoid concurrent creation/removal for the same name; the native CLI
is the final in-use guard. A full reset additionally needs review of all retained
volumes and sandbox-scoped credential bindings; never delete host-global credentials
as part of a routine reset. The smoke harness prints the disposable sandbox name
so the owner can inspect retained volumes after testing.

## Host diagnostics, JSON and ports

```bash
python3 bin/sbx-status.py status "$NAME"
python3 bin/sbx-status.py doctor
python3 bin/sbx-status.py ports "$NAME"
python3 bin/sbx-status.py publish "$NAME" 3000
python3 bin/sbx-status.py unpublish "$NAME" 3000
python3 bin/sbx-status.py identity "$NAME"
sbx df
```

The status helper is host-only and uses native structured output, allowing only
selected fields (no raw inspect, secret values or diagnostic logs). Status/doctor
are queries, not proof of effective isolation. Doctor reports the configured browser,
SSH and HTTPS-only settings and whether native diagnostics were obtained. It does
not upload anything. Native identity reads only SANDBOX_ID, SANDBOX_NAME,
WORKSPACE_DIR and IS_SANDBOX inside the requested sandbox; exec can start a stopped
sandbox, so it is an explicit separate operation. Review project names and paths
before sharing JSON or integrating it into a terminal status feed. SBX supplies these
variables and ignores caller overrides; do not treat them as cryptographic identity.

Publishing accepts one numeric sandbox TCP port and uses native ephemeral loopback
binding. It cannot request a public host address or fixed host port, nor the protected
9418 transport. Publishing can start a stopped sandbox. URL hints are HTTP examples
only (the actual protocol depends on the service). Existing non-loopback mappings
are reported, not automatically changed. Unpublish is explicit. No automated retry
or forced removal of conflicting mappings.

## MCP identity (explicit host registration only)

For your own authenticated HTTPS MCP endpoint, choose a **new** host registration
name and review the endpoint's privacy/authentication policy first:

```bash
sbx mcp add my-trusted-mcp --url https://mcp.example.com/mcp --sandbox-identity-headers
sbx mcp inspect my-trusted-mcp
sbx mcp load my-trusted-mcp --sandbox "$NAME"
# After use:
sbx mcp unload my-trusted-mcp --sandbox "$NAME"
```

The server receives X-SBX-Sandbox-ID and X-SBX-Sandbox-Name. They are correlation
metadata, not authentication or authorization. Do not enable them on Context7,
Serena or other external MCP by default, do not bypass SSRF checks, and do not
place credentials in URLs. No launcher changes host registrations or OAuth.
For an endpoint requiring a secret, use native host secret storage and approved
header binding. Client-profile use requires separate authorization.

## Pin audit and remaining gates

Read-only [registry and release asset audit](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/48889527837)
on candidate f891781 confirmed all six existing kit manifests, current candidate
digests, full V3 declaration differences and both architectures of yq/uv downloads.
Updated pins: Claude 2.1.341 (both profiles; API key helper now only in apikey mode,
not OAuth), Antigravity 1.5.29, OpenCode 2.5.0 and Copilot 1.0.124 (only provides
metadata changes, no capability declaration changes). Existing host-access and
Antigravity preflights remain mandatory. Node 24 and Go 1.27 stable-tag digests
refreshed; Debian and shell-docker unchanged. uv 0.13.14 uses downloaded and
publisher-matching SHA256 for arm64 and amd64; yq 4.54.3 remains current and both
hashes match. Registry digests establish byte identity, not independent signatures
or runtime compatibility.

Follow-up [read-only audit, 2026-12-12](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/49009687537):
the owner approved the Codex credential-contract update. Pins are now Claude
2.1.346 (both profiles), Codex 0.177.3, Antigravity 1.5.30, Copilot 1.0.125 and
OpenCode 2.5.1. Relative to the reviewed 0.175.0 Codex candidate, its declaration
changes only provides metadata; 0.175.0 adds API-key Authorization injection to
chatgpt.com. Review this exact provider binding during native authenticated smoke.
OpenCode's only capability change is Connection: close in its native gateway
configuration; no new credential destination or host mount. All other refreshed
kit capabilities are unchanged relative to the 11 December candidates.

Junie 26.9.21 now pins the latest audited official manifest (7acceebd).
The [December 12 registry audit](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/49014487680)
verified the manifest digest and identical kit declarations. Two same-tag
rebuilds were observed (84805b2d and 7acceebd), with different child digests
and no returned OCI referrers. The owner accepted this provenance limitation
on December 12, 2026. This is not independent publisher signature verification
or proof of unchanged runtime behavior. Native authenticated smoke remains required.

The same audit verified Temurin 25.0.5.1+2 for Linux arm64/amd64, Maven 3.10.3
against the publisher SHA512, and Gradle 9.9.4 against the publisher SHA256.
The Dockerfile now verifies all three archives with pinned SHA256 before extraction.
uv 0.13.15 is pinned for both architectures against the publisher digest; yq is
unchanged. Debian and shell-docker digests remain the audited pins.

The owner requires the latest LTS line where available, otherwise the latest stable supported release. Final project toolchains: Temurin Java 25.0.5.1+2 LTS (no Java 27), Node.js 26.15.0 LTS and Go 1.27.5, with exact multiarch OCI digests, plus Python 3.15.3 using the 20261211 publisher-verified standalone archives for both architectures. Existing vendor Node/Go/Python runtimes remain untouched; use `node26`, `npm26`, `go127` and `python3.15` for the pinned project toolchains. Serena uses Python 3.14.11 (active bugfix support); the pinned Serena release declares Python >=3.11,<3.15. Python 3.13 entered security-only support in October 2026 and is no longer installed by the shared mixin. Vendor runtimes are not replaced. The build checks Serena's exact interpreter version and CLI startup; native MCP smoke remains mandatory. Java 25 remains the default. Native smoke checks exact project toolchain versions; build and runtime remain pending.

Additional tools: pnpm 12.29.0, Bun 1.4.5 (official npm distribution), Corepack 0.37.0, Playwright CLI 0.1.26,
Serena 2.1.0 (Python 3.14.11), gopls 0.25.0, goimports 0.54.0, staticcheck
0.8.2, govulncheck 1.11.0, delve 1.27.2 and golangci-lint 2.16.0.
Use the pinned current toolchain only. pnpm uses its native pmOnFail=error policy.
Projects must adapt; no legacy compatibility shims or old-version acceptance tests.
CI checks installed pnpm 12.29.0 and a dependency-free fixture without a packageManager declaration, with networking disabled. The declaration can trigger pnpm 12's native config dependency resolution against the registry even when it matches the installed version; actual projects may use the already allowed npm registry. No legacy fallback or sandbox network policy change. Bun and bunx are exported
in the shared toolchain. npm comes from the Node image, not a separate installation.
For explicit Corepack use, run `/opt/sbx-dev/bin/corepack` (0.37.0). Native smoke checks that exact shared export and reports the PATH-resolved Corepack location; vendor binaries may take precedence and are not overwritten. The shared tool's version assertion remains mandatory in hosted CI and native smoke.
Vendor agent runtimes remain untouched. Registry integrity metadata is not
a complete transitive dependency lock. Serena MCP compatibility and the actual
toolchain build still require verification.

## Optional .NET 10 LTS

```bash
SBX_DOTNET=1 SBX_PERSISTENT_CACHE=1 codex-sbx
SBX_DOTNET=1 claude-sbx
```

The feature selects a separate -dotnet sandbox identity. SDK 10.0.405 Linux
arm64 and x64 are pinned to SHA256, downloaded and verified against Microsoft's
published SHA512 in [the audit](https://github.com/kjaniec-dev/docker-sandboxes/actions/runs/49012049609).
The SDK and necessary guest libraries are exported under /opt/sbx-dotnet; no host
mounts or vendor runtime changes. Public NuGet HTTPS endpoints are allowed only
in the opt-in mixin. With persistent cache, NUGET_PACKAGES is stored in the
sandbox-local retained volume. Private feeds are not enabled automatically.
Native smoke creates a disposable net10.0 xUnit project, restores, builds and
runs tests. Unity/Godot engine-dependent tests remain separate.

## Shared Node fallback

When an official workload supplies no Node or npm, the lifecycle hook exposes
`node` and `npm` through the shared Node 26 and bundled npm wrappers, rather
than linking directly to binaries without the exported library closure.
Native smoke prints the selected command, resolved location, exit status and
version for shared Node and ordinary Node/npm; loader diagnostics are reported
on failure. Existing vendor runtimes are not overwritten.

## Serena 2.1 MCP interface

Serena v2 adds a REPL interface, and newly generated configuration can select
that interface instead of separate MCP tools. The sandbox-local adapter now
explicitly selects `--agent-interface tools` for every agent, preserving the
documented symbol navigation/editing workflow without downgrading Serena.
Hosted CI exercises the adapter-generated command and real symbol lookup on
both Linux architectures. Existing conflicting user MCP configuration remains
fail-closed; do not overwrite user settings or remove valuable sandbox data.
Native smoke must still pass with the actual installed kit.

## OpenCode v3 dependency resolution

The official OpenCode mixin 2.5.1 requires coreutils, jq, flock and glibc >= 2.17.
The local workload now declares these features, with the companion Dockerfile
verifying the commands and minimum libc ABI in the pinned base before publishing
the declaration. The ABI minimum is not an installed package version or a
downgrade. No network permissions, agent pins or runtime versions are changed.
Hosted CI builds the workload on both architectures; the registry audit checks
the pinned mixin's requirement set. A successful env plan alone does not prove
that kit resolution succeeds at creation. Native smoke remains required.

## Antigravity global context discovery

The updated official Antigravity workload declares the native context profile
at `/home/agent/AGENTS.md` instead of beside the workspace. The smoke check
requires the shared staged guidance reference at that exact global location;
a legacy sibling file cannot satisfy the test. The pin audit verifies the
official descriptor's profile, and a regression fixture covers both the
expected path and rejection of missing or unrelated instructions. No context
delivery mechanism, agent pin or security setting changes.

## Manual macOS smoke: PENDING / NOT RUN

Owner only, from the exact candidate HEAD and a clean checkout. Preserve earlier
0.55 host settings migration, network review, Context7 credentials and Vertex
configuration. Never run this matrix on GitHub-hosted macOS without nested
virtualization. Do not reproduce restart failures on valuable sandbox state.

```bash
git rev-parse HEAD
brew upgrade docker/tap/sbx
sbx version --json
sbx ls --json # record identities before restart
sbx settings get secret.allowPlaintextHTTP # must be none
sbx settings get browser.enabled
sbx settings get ssh.agentForwardingEnabled
sbx daemon restart
sbx version --json
sbx ls --json # compare previous inventory and verify data
./tests/validate.sh
for agent in claude codex opencode junie; do
  SBX_PROFILE=personal ./tests/smoke.sh "$agent" || break
done
# Only after owner reviews Antigravity HTTP egress / ACP:
SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 SBX_PROFILE=personal ./tests/smoke.sh antigravity
for agent in claude copilot; do
  SBX_PROFILE=client ./tests/smoke.sh "$agent" || break
done
SBX_PROFILE=personal SBX_AUTO_PORTS=1 SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh codex
SBX_PROFILE=personal SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh claude
SBX_PROFILE=personal SBX_DOTNET=1 SBX_PERSISTENT_CACHE=1 ./tests/smoke.sh codex
SBX_PROFILE=client SBX_SMOKE_MODEL=1 ./tests/smoke.sh claude
SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh junie
SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh codex
python3 bin/sbx-status.py doctor
```

Record names printed by disposable smoke. On a disposable opt-in sandbox, run the
status/identity commands above, publish an actually listening HTTP service on a
loopback ephemeral port, check the URL, then unpublish. Review and remove only
the intended retained disposable volumes after sandbox removal. Recreate under
the same disposable name and verify a deleted cache no longer contains its marker.
If you have an approved test MCP HTTPS endpoint, verify its two identity headers,
auth, and unload it; otherwise mark this feature NOT TESTED. Check Context7 receives
no identity headers unless the owner explicitly changed its registration.

| Gate | Result | Evidence |
| --- | --- | --- |
| Exact HEAD, CLI and daemon >=0.56.0, existing sandbox inventory/data | PENDING | |
| All pinned manifests and package checksums reviewed | PENDING | |
| Native kit inspect/plans, normal and cache/port composition | PENDING | |
| Seven standard infrastructure smoke runs | PENDING | |
| Claude Vertex / Junie authenticated requests, HTTPS-only secret injection | PENDING | |
| Git worktrees, mounts, effective browser/SSH isolation and permissions | PENDING | |
| Native identity variables and JSON status/doctor | PENDING | |
| Cache survives restart and remove/recreate; profile/name isolation | PENDING | |
| Scoped volume removal and clean recreate | PENDING | |
| Ephemeral loopback publication, conflict/error and unpublish | PENDING | |
| Optional approved MCP identity endpoint | PENDING | |
| Owner acceptance on exact HEAD | PENDING | |

Keep Draft until owner confirms PASS; offline CI does not replace these checks.
