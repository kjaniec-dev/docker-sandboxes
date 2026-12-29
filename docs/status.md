# Read-only local sandbox overview

The host status utility works with Python 3.11+ and Docker Sandboxes 0.57.0+.
Run it from the `docker-sandboxes` checkout (on Windows, use `python` instead
of `python3` if that's your installed command):

```bash
python3 bin/sbx-status.py overview
python3 bin/sbx-status.py overview --kits
python3 bin/sbx-status.py overview --preview
python3 bin/sbx-status.py overview --kits --preview
```

All four invocations emit JSON. `overview` reports native sandbox names and
states, the local CLI/daemon version, recorded CPU/memory limits when present,
and disk usage/reclaimable estimates by resource type. Disk usage is a bounded
projection of the native `sbx df --format table` summary; it does not calculate
an aggregate estimate by adding potentially shared storage. If the CLI can't
measure a value or its summary format changes, the corresponding value or
section is explicitly unknown, partial, or unavailable. Use native `sbx df`
(and `sbx df --verbose` for local detail) when investigating missing values.

`declared_kits` lists the literal official OCI digest pins from the launcher's
repository environment files, with version comments when available. These are
**checkout declarations**, not proof that existing VMs were rebuilt with them.
`--kits` separately asks native `sbx inspect` for each sandbox's recorded official
kit references. Since the structured response is not a versioned public schema,
only recognized SBX OCI references and well-formed reported versions/digests
are emitted; local kit paths, unrecognized entries and malformed responses
remain partial or unavailable. Neither list proves the version of a binary
currently installed in a guest.

`--preview` invokes only `sbx prune --dry-run --format json` and
`sbx template prune --dry-run --format json` (no force, no all/tagged-images
selection). It reports candidate counts and recognized names/digests; an unknown
response is unavailable, not an empty candidate set. It never removes, creates,
starts, or stops a sandbox. Reclaimable estimates are not guaranteed savings;
shared data and concurrent operations can reduce or delay actual recovery.
Host-mounted files, logs and other caches aren't included in native disk accounting.

This view does not run code inside guests, alter policies, publish ports,
query registries, upload diagnostics or print raw inspect/diagnostic JSON.
Review names, IDs and declared kit references before sharing the local report.
Existing commands (`status`, `doctor`, `ports`, `volumes`, `identity`, and the
explicit mutation commands) are unchanged; `identity` is a separate operation
that can start a stopped sandbox.

Upstream command references:
[ls](https://docs.docker.com/reference/cli/sbx/ls/),
[df](https://docs.docker.com/reference/cli/sbx/df/),
[inspect](https://docs.docker.com/reference/cli/sbx/inspect/),
[prune](https://docs.docker.com/reference/cli/sbx/prune/),
[template prune](https://docs.docker.com/reference/cli/sbx/template/prune/).
The test suite verifies the native command boundary using representative
synthetic responses; an actual local SBX daemon remains necessary to confirm
measurement and exact response shapes on the target machine.
