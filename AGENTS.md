# Repository instructions

This repository targets Docker Sandboxes 0.56.0+ and Sandbox Kit V3 only.

Architecture rules:

- Prefer native SBX capabilities over custom scripts.
- Keep optional host-access and port-publication grants off by default; do not widen the shared dev mixin.
- Keep reusable skills in the native `sbx skills` store.
- Keep remote/host MCP servers in the native SBX MCP gateway.
- Keep Serena sandbox-local; never run it as a host `sbx mcp --command` server.
- Put shared tooling, policy and instructions in `mixins/dev`.
- Prefer the latest supported LTS major and verified stable patch for project toolchains whenever an official LTS line exists (Java, Node.js, .NET). For languages without formal LTS (Go, Python), prefer the latest stable supported release. Never adopt prereleases or non-LTS Java/Node majors by default. Use an actively maintained bugfix release for Python tooling; use an older active branch only when dependencies do not yet support the latest, and avoid security-only branches in new shared toolchain builds. Keep vendor harness runtimes and compatibility-critical tooling isolated; do not silently replace them. Pin image digests and binary checksums; confirm build and native smoke before merge.
- Use the shared pinned Node LTS (with bundled npm), pnpm and latest stable Bun for projects. Do not separately upgrade npm. Keep vendor harness runtimes isolated. Use the shared pinned pnpm release; use native pnpm strict version policy (`pnpm_config_pm_on_fail=error`). Projects must adapt to the shared toolchain. Do not add legacy compatibility shims, fallback versions, or legacy-project acceptance tests. Owners migrate project pins and lockfiles. Do not rewrite vendor runtimes. .NET is opt-in via SBX_DOTNET=1 with its own sandbox identity and scoped NuGet HTTPS policy. Project Java 25, Maven and Gradle are opt-in via SBX_JAVA=1, with a separate identity and scoped Maven/Gradle HTTPS policy. Junie's private trust runtime must not require or expose the project SDK.
- Put only agent-specific launch/auth/provider behavior in workloads or official agent kits.
- Prefer official Docker V3 workloads/mixins over copied descriptors.
- Do not add V2 compatibility, template tar handling, `harness_root`, infrastructure mounts, or per-agent rebuild wrappers.
- Keep Bash small. If structured config mutation is needed, prefer a small standard-library Python helper.
- Validate with `tests/validate.sh` and use `tests/smoke.sh` for real sandbox behavior.
