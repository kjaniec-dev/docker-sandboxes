#!/usr/bin/env python3
"""Export tool dependency closures without overlaying a workload's OS or libc."""
from pathlib import Path
import re
import shutil
import subprocess


def write_wrapper(root, name, target):
    wrapper = root / "bin" / name
    guard = ""
    if name == "jq":
        # Shell file identity handles relative paths and aliases without starting
        # Python for unrelated jq calls, options or filter expressions.
        guard = ('for sbx_jq_arg do\n'
                 '  if [ "$sbx_jq_arg" -ef "$HOME/.gemini/config/mcp_config.json" ] ||\n'
                 '     [ "$sbx_jq_arg" -ef "$HOME/.config/opencode/opencode.json" ]; then\n'
                 '    "' + str(root / "serena/bin/python") + '" "' + str(root / "jq-guard.py") +
                 '" "$sbx_jq_arg" || exit $?\n'
                 '  fi\n'
                 'done\n')
    wrapper.write_text('#!/bin/sh\nexport LD_LIBRARY_PATH="' + str(root / "lib") +
                       '${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
                       'export FONTCONFIG_FILE="' + str(root / "fonts.conf") +
                       '"\n' + guard + 'exec "' + target + '" "$@"\n')
    wrapper.chmod(0o755)


def main():
    root = Path("/opt/sbx-dev")
    shutil.copy2(next(Path("/tmp").glob("uv-*/uvx")), root / "bin/uvx")
    lib = root / "lib"
    lib.mkdir()
    executables = root / "libexec"
    executables.mkdir()
    for name in ("fdfind", "fzf", "just", "shellcheck", "shfmt", "sqlite3", "redis-cli",
                 "tree", "wget", "ssh", "git-lfs", "zip", "unzip", "make", "gh", "jq"):
        shutil.copy2(shutil.which(name), executables / name)
    shutil.copy2(next(Path("/usr/lib/postgresql").glob("*/bin/psql")), executables / "psql")
    for path in list(root.rglob("*")):
        if not path.is_file() or lib in path.parents:
            continue
        with path.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                continue
        output = subprocess.run(["ldd", str(path)], capture_output=True, text=True).stdout
        for source in re.findall(r"=> (/\S+)", output):
            name = Path(source).name
            if name.startswith(("libc.so", "libm.so", "libpthread.so", "libdl.so", "librt.so", "ld-linux")):
                continue
            if not (lib / name).exists():
                shutil.copy2(source, lib / name, follow_symlinks=True)
    shutil.copytree("/usr/share/fonts/truetype", root / "fonts")
    (root / "fonts.conf").write_text('<fontconfig><dir>/opt/sbx-dev/fonts</dir><cachedir>/tmp/sbx-dev-font-cache</cachedir></fontconfig>\n')
    targets = {path.name: str(path) for path in executables.iterdir()}
    targets.update(fd=str(executables / "fdfind"), serena=str(root / "serena/bin/serena"))
    # Keep vendor runtimes intact. Expose the pinned development toolchains
    # explicitly even when an official agent already supplies an older runtime.
    targets.update(node26=str(root / "node/bin/node"), go127=str(root / "go/bin/go"))
    for name, target in targets.items():
        write_wrapper(root, name, target)
    npm = root / "bin/npm26"
    npm.write_text('#!/bin/sh\nexec /opt/sbx-dev/bin/node26 /opt/sbx-dev/node/lib/node_modules/npm/bin/npm-cli.js "$@"\n')
    npm.chmod(0o755)
    for name in ("pnpm", "corepack", "playwright-cli"):
        target = (root / "npm/bin" / name).resolve(strict=True)
        if not target.is_relative_to(root / "npm"):
            raise RuntimeError(f"Unexpected npm CLI target: {name}")
        # Corepack respects project packageManager pins. For an unpinned project,
        # the pinned standalone pnpm is the global fallback.
        script = '#!/bin/sh\nexec /opt/sbx-dev/bin/node26 "' + str(target) + '" "$@"\n'
        if name == "pnpm":
            script = ('#!/bin/sh\nexec /opt/sbx-dev/bin/node26 "' +
                      str((root / "npm/bin/corepack").resolve(strict=True)) +
                      '" pnpm "$@"\n')
        (root / "bin" / name).write_text(script)
        (root / "bin" / name).chmod(0o755)
    pnpm_default = root / "bin/pnpm12"
    pnpm_default.write_text('#!/bin/sh\nexec /opt/sbx-dev/bin/node26 "' +
                            str((root / "npm/bin/pnpm").resolve(strict=True)) + '" "$@"\n')
    pnpm_default.chmod(0o755)
    python = root / "bin/python3.15"
    python.write_text('#!/bin/sh\nexec /opt/sbx-dev/python315/bin/python3.15 "$@"\n')
    python.chmod(0o755)


if __name__ == "__main__":
    main()
