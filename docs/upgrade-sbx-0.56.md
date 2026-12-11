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

Existing pins are the 2026-12-04 audited baseline from the 0.55 PR, not a claim
of the newest upstream harness or package. A read-only GitHub-hosted audit must
resolve stable tags, verify exact OCI digests, compare declarations and check
published package SHA-256 values before updating any reference. Changes in
capabilities, credentials, base images, context delivery or network permissions
require explicit review; do not switch to mutable latest tags. No runtime test
or new provenance claim is made by offline CI.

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
SBX_PROFILE=client SBX_SMOKE_MODEL=1 ./tests/smoke.sh claude
SBX_PROFILE=personal SBX_SMOKE_MODEL=1 ./tests/smoke.sh junie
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
