#!/usr/bin/env python3
"""Install checksum-pinned Linux CLI releases and the complete Git CLI prefix."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


def verify_checksum(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"release checksum mismatch: {path.name}")


def install_binary(archive, expected, member, dest):
    verify_checksum(archive, expected)
    # Copy only the expected regular member; never unpack arbitrary paths or links.
    if member is None:
        shutil.copyfile(archive, dest)
    else:
        with tarfile.open(archive, "r:*") as tar:
            matches = [item for item in tar.getmembers() if item.name == member]
            if len(matches) != 1 or not matches[0].isfile():
                raise ValueError(f"expected exactly one regular member: {member}")
            with tar.extractfile(matches[0]) as source, dest.open("wb") as target:
                shutil.copyfileobj(source, target)
    dest.chmod(0o755)


def download(url, destination):
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
                    "--max-time", "180", url, "--output", str(destination)], check=True)


def check_arm64_layout(path):
    # Apple Silicon SBX uses 16 KiB guest pages. A Linux arm64 binary built
    # only for 4 KiB pages may pass hosted CI but fail in that native guest.
    output = subprocess.check_output(["readelf", "-lW", str(path)], text=True)
    loads = [line.split() for line in output.splitlines() if line.strip().startswith("LOAD ")]
    if not loads or any((int(row[2], 16) - int(row[1], 16)) % 16384 != 0
                        or int(row[-1], 16) < 16384 for row in loads):
        raise RuntimeError(f"CLI binary is not 16 KiB page compatible: {path.name}")


def install_git(pins, directory, root, arch):
    version = pins["version"]
    archive = directory / "git.tar.xz"
    download(pins["url"], archive)
    verify_checksum(archive, pins["sha256"])
    with tarfile.open(archive, "r:xz") as tar:
        tar.extractall(directory, filter="data")
    source = directory / f"git-{version}"
    # Keep host/guest Git config and certificate conventions independent of the
    # installation prefix. Git 2.x still supports a native C-only core; no GUI.
    flags = [f"prefix={root / 'git'}", "sysconfdir=/etc", "NO_RUST=YesPlease",
             "NO_TCLTK=YesPlease", "NO_GETTEXT=YesPlease", "USE_LIBPCRE2=YesPlease",
             "INSTALL_SYMLINKS=YesPlease", "CFLAGS=-O2 -Wall"]
    if arch == "arm64":
        flags.append("LDFLAGS=-Wl,-z,max-page-size=65536")
    jobs = min(8, os.cpu_count() or 1)
    subprocess.run(["make", f"-j{jobs}", *flags, "all"], cwd=source, check=True)
    subprocess.run(["make", *flags, "install"], cwd=source, check=True)
    git = root / "git/bin/git"
    if arch == "arm64":
        check_arm64_layout(git)
        check_arm64_layout(root / "git/libexec/git-core/git-remote-http")
    actual = subprocess.check_output([git, "--version"], text=True).strip()
    if actual != f"git version {version}":
        raise RuntimeError(f"unexpected Git version: {actual}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=("amd64", "arm64"), required=True)
    parser.add_argument("--root", type=Path, default=Path("/opt/sbx-dev"))
    args = parser.parse_args()
    pins = json.loads(Path(__file__).with_name("cli-pins.json").read_text())
    root = args.root.resolve()
    executables = root / "libexec"
    executables.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sbx-cli-") as tmp:
        directory = Path(tmp)
        for name, tool in pins["tools"].items():
            artifact = tool["platforms"][args.arch]
            path = directory / name
            download(artifact["url"], path)
            install_binary(path, artifact["sha256"], artifact["member"], executables / name)
            if args.arch == "arm64":
                check_arm64_layout(executables / name)
            print(f"Installed pinned {name} {tool['version']}", flush=True)
        install_git(pins["git"], directory, root, args.arch)


if __name__ == "__main__":
    main()
