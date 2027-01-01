# Optional game kits

Use the personal launcher in the **project checkout**. Both flags default to
off and accept only 0 or 1. They change the sandbox identity, not an existing
VM, host tool installation, workspace, MCP registration or disk quota.

| Flag | Adds | Name suffix without other options |
| --- | --- | --- |
| `SBX_GAMEDEV=1` | Blender 5.3.1, ImageMagick 7, FFmpeg/ffprobe, Khronos glTF validation and asset-check | `-gamedev` |
| `SBX_GODOT=1` | Headless Godot 4.8 stable Mono, bundled Godot packages, existing .NET 10 SDK and NuGet permission | `-dotnet-godot` |

### Windows (PowerShell)

Use a fresh terminal per lane. For Unity art, in its own worktree:

```powershell
$env:SBX_GAMEDEV = "1"
$env:SBX_LANE = "art"
codex-sbx
```

For Godot gameplay, in a different terminal/worktree:

```powershell
$env:SBX_GODOT = "1"
# Also set $env:SBX_GAMEDEV = "1" here if processing art.
claude-sbx
```

Remove flags to return to project defaults:
`Remove-Item Env:SBX_GAMEDEV,Env:SBX_GODOT,Env:SBX_LANE -ErrorAction SilentlyContinue`.
Lanes separate guests, **not** files. Use separate Git worktrees for writers.
In direct mode save outputs in the mounted project, not the guest home or /tmp.
Clone mode uses a separate copy. Only image layers are shareable; builds, caches
and intermediate files still cost space. Check `sbx df --verbose` on the host.

### macOS/Linux

```bash
SBX_GAMEDEV=1 SBX_DOTNET=1 SBX_LANE=art codex-sbx
SBX_GODOT=1 SBX_GAMEDEV=1 SBX_LANE=scene claude-sbx
```

[Project profiles](project-workflows.md) accept boolean `gamedev` and `godot`.
Explicit environment flags win. Godot selects .NET once. If effective `dotnet`
is explicitly false, remove the opt-out or set `SBX_DOTNET=1`. A lane alias must
list **all** selected features including implied `dotnet`. Existing aliases
that only declare `dotnet` will not match a game kit; use a new lane.

### In the guest

```bash
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/export.py
asset-check build/watchtower.glb --max-triangles 15000 --max-size 12
asset-check build/watchtower.fbx
magick identify -format '%wx%h %[channels]\n' textures/stone.png
ffprobe -v error -show_streams sounds/bell.wav
godot --version
godot --path game --import
```

Examples assume project-specific inputs. Run only trusted export scripts. Keep
source .blend files outside engine import folders; export FBX for Unity and
self-contained GLB for Godot. `asset-check` starts a fresh Blender process and
does not edit the source. It checks GLB with the checksum-pinned Khronos npm
validator via dev's node26, imports either format, reports evaluated mesh
triangles and world bounds in metres at the initial pose, and fails on import
errors, unresolved file images known to Blender, empty geometry or exceeded
limits. Limits are optional; supply each project's actual budget. Not a shader,
material fidelity, animation, GPU or in-engine performance test.

`GODOT` and `GODOT_BIN` point to the headless wrapper. Use the project's own
restore, build and smoke scripts. The editor's offline NuGet source is
`/opt/sbx-godot/editor/GodotSharp/Tools/nupkgs`. The kit does not rewrite
NuGet.Config, install export templates, start a host service, add runtime
network grants beyond the existing .NET kit, or include Unity Editor.
Use the host for Unity EditMode/PlayMode, GPU previews, input and sound checks.
Do not import into the same checkout concurrently with an open editor.

### Packaging and verification

- Linux AMD64 uses the upstream Blender archive with bundled Python. Upstream
  5.3.1 has no Linux ARM64 archive. ARM64 uses the same Blender version from a
  dated, signed Debian snapshot with private loader, Python and libraries. It
  does not add Sid to the guest. Different builds need not export identical bytes.
- The [Blender release manifest](https://download.blender.org/release/Blender5.3/blender-5.3.1.sha256),
  [Debian snapshot](https://snapshot.debian.org/archive/debian/20261229T000000Z/),
  [Khronos validator](https://github.com/KhronosGroup/glTF-Validator) and
  [Godot release](https://github.com/godotengine/godot/releases/tag/4.8-stable)
  are the sources for the pinned downloads. Update both architectures together.
- Run `./tests/validate.sh --offline` for launcher tests; use `./tests/validate.sh`
  with SBX for inspection and plans. Game kits CI exports actual V3 overlays
  for both CPUs, verifies GLB/FBX round trips and failure cases, PNG and audio,
  then builds and runs a temporary C# scene without a network.
- Before merging, from the sandbox repo on a supported host, run
  `SBX_PROFILE=personal SBX_GAMEDEV=1 SBX_GODOT=1 SBX_SMOKE_MODEL=0 ./tests/smoke.sh codex`.
  This creates a disposable sandbox. In a new Windows session using both
  flags, the individual guest checks are `sh /opt/sbx-gamedev/smoke.sh` and
  `sh /opt/sbx-godot/smoke.sh`. No project assets are required.
