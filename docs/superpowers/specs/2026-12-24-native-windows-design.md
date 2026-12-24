# Native Windows launcher

Run the personal agents (Claude, Codex, OpenCode, Antigravity and Junie) on Windows 11 with native `sbx.exe` and Git for Windows. No WSL, client/Vertex support on Windows, kit updates, policy relaxations or automatic host changes. Unix client behavior remains available.

## Approach

Keep Bash only as the Unix entry point and use one Python standard-library launcher for argument construction, validation, provisioning, Context7, attachment and pre/post auditing. PowerShell 7.3+ entry points invoke the same launcher. Separate Bash/PowerShell implementations would drift; Git Bash would introduce MSYS path translation and still lack native audit semantics.

On Windows use the resolved local drive workspace, normal Windows path arguments for provisioning, and workspace-relative guest worktree paths (for `env exec`, resolve the guest workspace first). Keep Unix sandbox names and argument ordering stable; use case-normalized Windows paths for names. Treat NTFS reparse points as links in metadata and worktree traversal. Never follow them during quarantine. Fail closed if policy, Git checks or audit cannot complete. Preserve child exit codes and wait before postflight; document limits of Windows console termination and forceful process termination. No network, credential or optional toolchain grants beyond existing defaults.

## Verification

Existing Unix offline suite remains the regression gate. Add native Windows hosted tests with an executable SBX boundary stub, real Git for Windows, PowerShell argv forwarding and junction fixtures. Document separate owner-run native SBX acceptance using a disposable repository, including Ctrl+C, linked worktree, optional features and each personal agent. No native runtime pass is claimed by mock CI.
