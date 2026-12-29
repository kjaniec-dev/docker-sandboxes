"""Locate the selected Git checkout without a recursive metadata audit."""
import os
from pathlib import Path
import re
import stat

from audit_support import is_link


def routed_path(value, directory):
    target = Path(value)
    if os.name == "nt" and (target.drive or target.root) and not target.is_absolute():
        raise UnsafeMetadata(f"{directory}: ambiguous Windows routing path")
    return target if target.is_absolute() else directory / target


def routing_text(path):
    return path.read_text(encoding="utf-8" if os.name == "nt" else None)


def safe_windows_root(root):
    if os.name == "nt":
        regular(root, directory=True)
        if root.resolve(strict=True) != root or not re.fullmatch(r"[A-Za-z]:", root.drive):
            raise UnsafeMetadata(f"{root}: workspace is not a canonical local Windows path")


def metadata_name(name):
    return name.lower() if os.name == "nt" else name


class UnsafeMetadata(Exception):
    pass


def regular(path, directory=False):
    mode = path.lstat().st_mode
    if is_link(path) or not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
        raise UnsafeMetadata(f"{path}: expected a real {'directory' if directory else 'file'}")


QUARANTINE_RECOVERY = (
    "quarantined Git metadata present; do not run Git or use a Git-aware prompt inside it "
    "before manually inspecting config and hooks with trusted tools; then restore or remove it"
)


def reject_git_routing_env():
    if any(os.environ.get(key) for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")):
        raise UnsafeMetadata("unset Git repository-routing environment variables before launching")


def discover(allow_linked=False):
    cwd = Path.cwd().resolve() if os.name == "nt" else Path.cwd()
    for path in (cwd, *cwd.parents):
        if any(path.glob(".git.sbx-quarantine-*")):
            raise UnsafeMetadata(f"{path}: {QUARANTINE_RECOVERY}")
        if os.path.lexists(path / ".git"):
            marker = path / ".git"
            if is_link(marker):
                raise UnsafeMetadata(f"{marker}: metadata symlink")
            if marker.is_dir():
                return path, path
            if not allow_linked:
                raise UnsafeMetadata("linked worktree: launch from the main Git checkout")
            regular(marker)
            text = routing_text(marker)
            if not text.startswith("gitdir: ") or "\n" in text.strip():
                raise UnsafeMetadata(f"{marker}: malformed worktree link")
            target = routed_path(text[len("gitdir: "):].strip(), path)
            regular(target, directory=True)
            target = target.resolve()
            if metadata_name(target.parent.name) != "worktrees" or metadata_name(target.parent.parent.name) != ".git":
                raise UnsafeMetadata(f"{marker}: worktree link does not point into a main Git registry")
            root = target.parent.parent.parent
            regular(root / ".git", directory=True)
            if not path.resolve().is_relative_to((root / ".worktrees").resolve()):
                raise UnsafeMetadata("linked worktree must be inside the main checkout's .worktrees directory")
            backpointer = target / "gitdir"
            regular(backpointer)
            backlink = routed_path(routing_text(backpointer).strip(), target)
            if backlink.resolve() != marker.resolve():
                raise UnsafeMetadata(f"{marker}: worktree registry backpointer does not match")
            return root, path
    raise UnsafeMetadata("run from inside a Git repository")
