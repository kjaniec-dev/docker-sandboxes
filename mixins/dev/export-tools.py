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
    # Git and LFS must resolve each other from the same kit while keeping
    # vendor credential helpers and the original PATH available afterward.
    path = ('export PATH="' + str(root / "bin") + ':$PATH"\n'
            if name in {"git", "git-lfs"} else "")
    wrapper.write_text('#!/bin/sh\n' + path + 'export LD_LIBRARY_PATH="' + str(root / "lib") +
                       '${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
                       'export FONTCONFIG_FILE="' + str(root / "fonts.conf") +
                       '"\n' + guard + 'exec "' + target + '" "$@"\n')
    wrapper.chmod(0o755)


def create_cli_wrappers(root):
    executables = root / "libexec"
    targets = {path.name: str(path) for path in executables.iterdir()}
    targets.update(fdfind=str(executables / "fd"), git=str(root / "git/bin/git"),
                   serena=str(root / "serena/bin/serena"))
    # Keep vendor runtimes intact. Expose pinned development toolchains explicitly.
    targets.update(node26=str(root / "node/bin/node"), go127=str(root / "go/bin/go"))
    for name, target in targets.items():
        write_wrapper(root, name, target)


def collect_dependencies(root):
    lib = root / "lib"
    lib.mkdir(exist_ok=True)
    seen = set()
    for path in list(root.rglob("*")):
        if not path.is_file() or lib in path.parents:
            continue
        # Git installs many hardlinked helper names: inspect each inode once.
        stat = path.stat()
        identity = (stat.st_dev, stat.st_ino)
        if identity in seen:
            continue
        seen.add(identity)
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


def main():
    root = Path("/opt/sbx-dev")
    shutil.copy2(next(Path("/tmp").glob("uv-*/uvx")), root / "bin/uvx")
    executables = root / "libexec"
    executables.mkdir(exist_ok=True)
    for name in ("sqlite3", "redis-cli", "tree", "wget", "ssh", "zip", "unzip", "make"):
        shutil.copy2(shutil.which(name), executables / name)
    shutil.copy2(next(Path("/usr/lib/postgresql").glob("*/bin/psql")), executables / "psql")
    collect_dependencies(root)
    shutil.copytree("/usr/share/fonts/truetype", root / "fonts")
    (root / "fonts.conf").write_text('<fontconfig><dir>/opt/sbx-dev/fonts</dir><cachedir>/tmp/sbx-dev-font-cache</cachedir></fontconfig>\n')
    create_cli_wrappers(root)
    npm = root / "bin/npm26"
    npm.write_text('#!/bin/sh\nexec /opt/sbx-dev/bin/node26 /opt/sbx-dev/node/lib/node_modules/npm/bin/npm-cli.js "$@"\n')
    npm.chmod(0o755)
    for name in ("pnpm", "corepack", "playwright-cli", "bun", "bunx"):
        target = root / "npm/bin" / name
        if not target.resolve(strict=True).is_relative_to(root / "npm"):
            raise RuntimeError(f"Unexpected npm CLI target: {name}")
        # pnpm 12 may be a native executable; do not pass it to node.
        # Use native strict version policy; no compatibility fallback.
        wrapper = root / "bin" / name
        policy = 'export pnpm_config_pm_on_fail=error\n' if name == "pnpm" else ''
        wrapper.write_text('#!/bin/sh\nexport PATH=/opt/sbx-dev/node/bin:$PATH\n' + policy +
                           'export LD_LIBRARY_PATH=/opt/sbx-dev/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}\n'
                           'exec "' + str(target) + '" "$@"\n')
        wrapper.chmod(0o755)
    (root / "bin/pnpm12").symlink_to("pnpm")
    python = root / "bin/python3.15"
    python.write_text('#!/bin/sh\nexec /opt/sbx-dev/python315/bin/python3.15 "$@"\n')
    python.chmod(0o755)


if __name__ == "__main__":
    main()
