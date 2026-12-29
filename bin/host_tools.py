"""Find native host tools without shell interpretation or implicit CWD search."""
import os
from pathlib import Path
import shutil


def executable(name):
    if os.name != "nt":
        path = shutil.which(name)
        if path:
            return path
    else:
        # Windows CreateProcess otherwise searches the working directory before
        # PATH. Require native executables and absolute PATH entries (not .cmd).
        cwd = Path.cwd().resolve()
        workspaces = [p for p in (cwd, *cwd.parents) if os.path.lexists(p / ".git")]
        for directory in os.get_exec_path():
            base = Path(directory.strip('"'))
            if base.is_absolute() and base.resolve() != cwd:
                candidate = base / (name + ".exe")
                if candidate.is_file():
                    candidate = candidate.resolve()
                    if not any(candidate.is_relative_to(root) for root in workspaces):
                        return str(candidate)
    raise FileNotFoundError(f"'{name}' not found in trusted host PATH")
