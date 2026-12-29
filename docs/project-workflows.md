# Personal project profiles and isolated work

Default launches still use the same direct-mounted workspace and sandbox name.
Nothing is enabled just by updating the launcher. No existing sandbox is
stopped, removed, resized or recreated. The client profile is unchanged.

## Configure once per computer

In the owner-controlled directory
`${XDG_CONFIG_HOME:-$HOME/.config}/docker-sandboxes` (on Windows,
`$env:USERPROFILE\.config\docker-sandboxes` unless HOME or XDG_CONFIG_HOME
is set), create `projects.json` using [the example](../env/projects.json.example).
Use absolute paths to the **main Git checkout**, not the basename of a project
or a linked worktree. Replace the example paths for each computer; in Windows JSON use a path such as `"D:\\projects\\heatfall"`. The launcher selects exactly the
resolved checkout; it does not trust a config file in a repository or
automatically enable access based on a project's contents.

For example, set 4 vCPUs and 8 GiB for a Unity or Godot project with the
.NET/cache kits. These are starting points, not measurements or guarantees:
leave enough resources for the host editor and other agents. Then
`cd` to that project and run the usual `codex-sbx` or `claude-sbx`.

| JSON property | Purpose |
| --- | --- |
| `cpus`, `memory` | Native sandbox creation limits; integer 1–256 and size like `8g` (minimum 512 MiB). Omit to use the normal environment defaults. |
| `dotnet`, `java`, `persistentCache`, `autoPorts` | Boolean values selecting the existing optional kits and identities. Defaults unchanged. |
| `clone` | Boolean; opt-in SBX private clone, default false. |
| `mcp` | List of existing, deliberately authorized host MCP registration names. The launcher loads them after Context7, never adds registrations or supplies credentials. |
| `readOnlyWorkspaces` | List of existing absolute directory paths, mounted through native SBX with `readOnly: true`. |

Explicit `SBX_DOTNET`, `SBX_JAVA`, `SBX_PERSISTENT_CACHE`, `SBX_AUTO_PORTS`
and `SBX_CLONE` values (`0` or `1`) override the corresponding project
setting. `SBX_PROJECT_PROFILE=off` skips the file for a launch, so you can
return to the usual configuration without editing it. Explicit environment
flags continue to work. All new features are personal-profile only; existing
client profile flags are unchanged.

When a profile needs resource limits, extra mounts or clone mode, the launcher
writes a stable content-addressed native environment overlay under
the host configuration directory's `project-envs/`. It contains no host
commands, credentials, or arbitrary environment variables. Resource, additional
workspace and MCP changes select a new `-p<digest>` name; clone mode adds
`-clone`. Existing feature-only suffixes remain the same. Therefore previous
sessions remain available by their original name, and configuration changes
do not force migration or move data. Use the same profile configuration to
reattach, and keep the generated overlay if you need to use native environment
subcommands with the same environment files. No generated config or VM is
automatically deleted. Avoid declaring conflicting settings in the existing
machine-local personal overlay.

## Isolated jobs with the private clone

For a standalone backend or tooling task, launch from the main checkout:

```bash
SBX_CLONE=1 codex-sbx
```

PowerShell:

```powershell
$env:SBX_CLONE = "1"
codex-sbx
Remove-Item Env:SBX_CLONE
```

This uses the native SBX workspace clone flag in its environment definition.
It refuses linked worktrees in clone mode instead of silently cloning the
wrong checkout. The clone has its own writable Git state; the original checkout
is mounted read-only and can still be **read**, including ignored/untracked
files. Do not treat clone mode as protecting host workspace secrets from reading.
You must deliberately move committed work back using native Git workflows.
Unity/Godot/UE running on the host will not see the guest's edits live.
Keep direct mount for that workflow. See [native Git workflows](https://docs.docker.com/sandboxes-cli/workflows/git/).

Read-only additional workspaces remain direct native mounts, even with a cloned
primary workspace. Choose the smallest directory required, never a secret
store or an entire home directory. The launcher rejects overlaps with the
primary checkout, its host configuration, launcher/executables, or other
selected directories. SBX also enforces its own mount restrictions and
environment plan approval. Never mount config or files containing host commands
where an agent could change them. MCP selection does not prevent discovery of
other globally registered servers through the native gateway; keep registrations
and credentials limited to approved services.

## Check a new profile (disposable checkout)

1. Launch once with and without a sample profile and inspect the native plan,
   name and resource limits. The existing direct sandbox should still be
   available. Confirm that .NET/Java/cache selection matches the profile.
2. Select a harmless existing documentation directory as an additional
   workspace; verify it is readable but not writable to the guest.
3. In a separate main checkout with a committed fixture, opt into clone mode;
   edit a disposable file and check that the host checkout did not change.
4. Use a configured registered MCP only when its native endpoint is running.
   Check the correct sandbox receives it. An attachment failure must prevent
   agent launch.
5. Run [the read-only status overview](status.md).

CI checks the launcher and native argument/overlay contracts using an SBX stub.
A real local VM is necessary to confirm SBX runtime mounting, resource
allocation, clone transport, MCP and actual disk report schema. No host sandbox
is automatically recreated or removed for these checks.

Upstream: [native environment files](https://docs.docker.com/sandboxes-cli/configuration/environment-files/),
[native MCP](https://docs.docker.com/reference/cli/sbx/mcp/).
