# Native Windows 11 (personal profile)

The personal agents use the same V3 kits and launcher policy on Windows as on
macOS/Linux. Windows support is for native Windows drives, not WSL shares or
the client/Vertex profile. The offline Windows CI uses real Git for Windows and
PowerShell, with an SBX executable stub; an actual local Docker Sandboxes daemon
and each agent still require owner acceptance.

## Setup

Use current Windows 11 x64, native [Docker Sandboxes 0.57.0+](https://docs.docker.com/sandboxes-cli/install/),
Windows Hypervisor Platform per Docker's prerequisites, Git for Windows 2.48+
(relative worktrees) and Python 3.11+ with `python.exe` on PATH. Use PowerShell
7.3+ (not Windows PowerShell 5.1). Keep the launcher checkout and trusted
executables/configuration outside every agent-writable workspace. Do not put
project-controlled directories on the host PATH. Do not bypass execution policy;
if your policy disallows locally checked-out scripts, review it first.

Clone this repo into a trusted location, e.g. `C:\DevTools\docker-sandboxes`.
Add its bin directory to your user PATH using Windows environment settings, or
for this PowerShell session:

```powershell
$env:Path = "C:\DevTools\docker-sandboxes\bin;$env:Path"
Get-Command python.exe, git.exe, sbx.exe, codex-sbx
sbx.exe version
$env:SBX_PROFILE = "personal"
```

Sign in and register Context7/skills through the existing native SBX steps in
the README. Review host security settings and agent-specific egress as explained
there; the launcher never changes host settings. Native Windows does not require
Docker Desktop. Machine overlays remain at `$HOME\.config\docker-sandboxes\personal.sbxenv.yaml`
(or `XDG_CONFIG_HOME\docker-sandboxes`). Use only Windows-native, trusted host
commands in an optional overlay. Vertex/client and Copilot are not enabled here.

From a trusted Git checkout with `.worktrees/` ignored and untracked:

```powershell
claude-sbx
codex-sbx
opencode-sbx
junie-sbx
# Only after reviewing additional Antigravity egress (see README)
$env:SBX_ACCEPT_ANTIGRAVITY_NETWORK = "1"
agy-sbx

$env:SBX_DOTNET = "1" # optional, separate identity; e.g. Unity/Godot C# projects
codex-sbx
Remove-Item Env:SBX_DOTNET

# From a separate linked worktree, select an independent lane identity.
$env:SBX_DOTNET = "1"
$env:SBX_LANE = "sol"
codex-sbx
Remove-Item Env:SBX_LANE, Env:SBX_DOTNET
```

See [parallel lanes and name aliases](project-workflows.md#parallel-agent-lanes-in-the-same-project)
for optional reuse of existing names and the shared-workspace caveat.

All optional features remain off unless explicitly enabled. No host paths,
credentials or network grants are copied implicitly. The recursive Git audit and automatic
quarantine are also off by default. For a trusted repository, launch without setting
`SBX_GIT_AUDIT`. Opt in to the previous compatible policy with
`$env:SBX_GIT_AUDIT = "compatible"` or to the stricter policy with
`$env:SBX_GIT_AUDIT = "strict"`. Use `Remove-Item Env:SBX_GIT_AUDIT` to return to the default. For linked worktrees that
must be usable in both host and Linux guest, use Git 2.48+ on both sides and
create them with `git worktree add --relative-paths ...` (see
[Git documentation](https://git-scm.com/docs/git-worktree)). That enables the
relative-worktrees extension, so older Git clients cannot use the repository.
The launcher does not rewrite existing routing files or change repository
configuration. The Windows host uses local drive syntax for provisioning and
guest-relative paths for agent attachment. Selected-workspace routing checks
remain enabled, including the guard against a junction at `.worktrees/`.
In opt-in audit modes, the metadata audit rejects junctions and other reparse
points in administrative traversal, and does not follow them during quarantine.
As on Unix, compatible mode trusts command-bearing integrations. Even without
administrator privileges, shared Git metadata can affect host files accessible
to your Windows account; the default is appropriate only for trusted workspaces.

## Native owner acceptance (not covered by hosted CI)

Use a fresh disposable local NTFS checkout, no real credentials in its files,
and no Git-aware prompt during the audit checks. Create and commit an ignored
`.worktrees/` directory rule and a tiny text file. Test all five personal
agents using a normal authenticated, harmless response; test each from the
main checkout and a relative linked worktree, checking guest `pwd` and host
file synchronization. Test reattachment without losing state, then exercise
Java, .NET, persistent cache and optional port publication separately if wanted.
Confirm the expected distinct sandbox names and no unexpected host access.
First test the default mode: verify Ctrl+C and failed provisioning preserve
exit status and do not audit or quarantine metadata. Then enable strict mode
in the disposable repository and confirm the audit runs after the child returns.
Test strict postflight quarantine using harmless non-sample Git hook content only in
this disposable repository; verify metadata is renamed rather than deleted, external
repositories untouched, and normal reattachment blocked until reviewed recovery.
Never run host Git or use a Git-aware prompt when quarantine is incomplete.

Ctrl+C/Ctrl+Break are console events delivered to the attached native processes.
The Python supervisor waits for the CLI and, when enabled, audits afterward; closing the
terminal, forcefully stopping processes, host crashes and background activity
are not covered. Review the [audit limitations and recovery](git-metadata.md).
