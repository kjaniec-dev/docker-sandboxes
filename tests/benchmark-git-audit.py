#!/usr/bin/env python3
"""Compare read-only pre/postflight timing in a disposable large worktree fixture."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time


AUDIT = Path(__file__).resolve().parents[1] / "bin/audit-git.py"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worktrees", type=int, default=24)
    parser.add_argument("--directories", type=int, default=350, help="nested directories per worktree")
    parser.add_argument("--files", type=int, default=5, help="files per directory")
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if min(args.worktrees, args.directories, args.files, args.rounds) < 1:
        parser.error("all counts must be positive")
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")

    with tempfile.TemporaryDirectory(prefix="sbx-audit-perf-") as temporary:
        repo = Path(temporary).resolve() / "synthetic"
        repo.mkdir()

        def git(*command):
            subprocess.run(["git", "-C", str(repo), *command], check=True, capture_output=True, env=env)

        git("init", "--quiet", "--template=")
        git("commit", "--quiet", "--allow-empty", "-m", "initial")
        for number in range(args.worktrees):
            worktree = repo / ".worktrees" / f"w{number:02d}"
            git("worktree", "add", "--quiet", "--detach", str(worktree))
            for index in range(args.directories):
                path = worktree / "Library" / f"d{index:04d}"
                path.mkdir(parents=True, exist_ok=True)
                for item in range(args.files):
                    (path / f"f{item}.asset").touch()
        count = args.worktrees * args.directories
        print(f"fixture: {args.worktrees} linked worktrees, {count:,} directories, {count * args.files:,} files")

        def run(*command):
            start = time.perf_counter()
            result = subprocess.run([sys.executable, str(AUDIT), *command], cwd=repo, env=env,
                                    check=True, capture_output=True)
            return result.stdout, time.perf_counter() - start

        for label, flag in [("full compatible", "--allow-integrations"), ("fast", "--fast")]:
            pre, post = [], []
            for _ in range(args.rounds):
                output, elapsed = run(flag, "--discover-launch")
                pre.append(elapsed)
                root, identity, _, *snapshot = json.loads(output)
                _, elapsed = run(flag, root, identity, *snapshot)
                post.append(elapsed)
            print(f"{label}: preflight {statistics.median(pre):.3f}s "
                  f"({min(pre):.3f}–{max(pre):.3f}s), postflight {statistics.median(post):.3f}s "
                  f"({min(post):.3f}–{max(post):.3f}s)")


if __name__ == "__main__":
    main()
