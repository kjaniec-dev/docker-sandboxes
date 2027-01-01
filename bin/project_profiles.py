"""Owner-controlled, narrowly typed project settings for the native SBX launcher."""
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from audit_support import is_link
from git_workspace import safe_windows_root


FEATURE_KEYS = {
    "SBX_DOTNET": "dotnet",
    "SBX_JAVA": "java",
    "SBX_GAMEDEV": "gamedev",
    "SBX_GODOT": "godot",
    "SBX_PERSISTENT_CACHE": "persistentCache",
    "SBX_AUTO_PORTS": "autoPorts",
}
ALLOWED = {*FEATURE_KEYS.values(), "cpus", "memory", "clone", "mcp", "readOnlyWorkspaces", "laneAliases"}


LANE_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LANE_AGENTS = {"claude", "codex", "opencode", "antigravity", "junie"}


def valid_lane(value):
    return isinstance(value, str) and 1 <= len(value) <= 16 and LANE_PATTERN.fullmatch(value) is not None


def lane_aliases(value):
    """Explicit suffixes after the canonical agent/project/hash prefix only."""
    if not isinstance(value, dict) or set(value) - LANE_AGENTS:
        raise ValueError("laneAliases must map personal agent names to lane/suffix objects")
    for lanes in value.values():
        if not isinstance(lanes, dict) or len(lanes) > 32:
            raise ValueError("laneAliases must map at most 32 lanes per agent")
        suffixes = []
        for lane, alias in lanes.items():
            if not valid_lane(lane) or not isinstance(alias, dict) or set(alias) != {"suffix", "features"}:
                raise ValueError("laneAliases requires valid lane names with suffix and features")
            suffix, features = alias["suffix"], alias["features"]
            if (not isinstance(suffix, str) or not 1 <= len(suffix) <= 32 or
                    not LANE_PATTERN.fullmatch(suffix) or
                    any(part in {"lane", "clone"} or re.fullmatch(r"p[0-9a-f]{8}", part)
                        for part in suffix.split("-"))):
                raise ValueError("laneAliases requires literal legacy suffixes (not full names)")
            if (not isinstance(features, list) or
                    any(not isinstance(key, str) or key not in FEATURE_KEYS.values() for key in features) or
                    len(set(features)) != len(features)):
                raise ValueError("laneAliases features must list unique known feature keys")
            suffixes.append(suffix)
        if len(set(suffixes)) != len(suffixes):
            raise ValueError("laneAliases must not assign the same suffix to multiple lanes of one agent")
    return value


def overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def literal_path(value):
    if (not isinstance(value, str) or not value or
            any(char in value for char in ("\x00", "\r", "\n", "${{"))):
        raise ValueError("project profile paths must be literal absolute paths")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("project profile paths must be absolute")
    return path


def json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key in project profile JSON")
        result[key] = value
    return result


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


@dataclass
class ProjectProfile:
    flags: dict = field(default_factory=dict)
    clone: bool = False
    options: dict = field(default_factory=dict)
    workspaces: list = field(default_factory=list)
    mcp: tuple = ()
    lane_aliases: dict = field(default_factory=dict)

    def tag(self):
        # Creating with a different resource/mount/MCP selection must not
        # silently reuse a previously configured sandbox or its approvals.
        if not (self.options or self.workspaces or self.mcp):
            return ""
        value = canonical([self.options, self.workspaces, self.mcp])
        return "-p" + hashlib.sha256(value.encode("ascii")).hexdigest()[:8]

    def native(self):
        value = {"schemaVersion": "1"}
        if self.clone:
            value["workspace"] = {"path": "${{ env.args.workspace }}", "clone": True}
        if self.options:
            value["sandboxOptions"] = self.options
        if self.workspaces:
            value["additionalWorkspaces"] = self.workspaces
        return value


def load(config, repo, home, protected, personal):
    mode = os.environ.get("SBX_PROJECT_PROFILE", "on")
    if mode not in {"on", "off"}:
        raise ValueError("SBX_PROJECT_PROFILE must be on or off")
    clone_override = os.environ.get("SBX_CLONE")
    if clone_override is not None and clone_override not in {"0", "1"}:
        raise ValueError("SBX_CLONE must be 0 or 1")
    if not personal:
        if clone_override == "1":
            raise ValueError("SBX_CLONE is supported by the personal profile only")
        return ProjectProfile()

    root = repo.resolve()
    config = config.resolve()
    source = config / "projects.json"
    settings = {}
    if mode == "on" and os.path.lexists(source):
        if overlap(config, root):
            raise ValueError("project configuration must live outside the mounted workspace")
        if is_link(source) or not source.is_file() or source.stat().st_size > 256 * 1024:
            raise ValueError("projects.json must be a regular JSON file no larger than 256 KiB")
        document = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=json_object)
        if not isinstance(document, dict):
            raise ValueError("projects.json must map absolute checkout paths to settings")
        matched = False
        for key, entry in document.items():
            path = literal_path(key).resolve()
            if path == root:
                if matched:
                    raise ValueError("multiple project profiles match the selected checkout")
                matched = True
                settings = entry
    if not isinstance(settings, dict) or set(settings) - ALLOWED:
        raise ValueError("project profile contains unknown fields or is not an object")
    result = ProjectProfile(lane_aliases=lane_aliases(settings.get("laneAliases", {})))
    for flag, key in FEATURE_KEYS.items():
        if key in settings:
            if type(settings[key]) is not bool:
                raise ValueError(f"{key} must be a JSON boolean")
            result.flags[flag] = settings[key]
    clone = settings.get("clone", False)
    if type(clone) is not bool:
        raise ValueError("clone must be a JSON boolean")
    result.clone = clone if clone_override is None else clone_override == "1"
    if "cpus" in settings:
        cpus = settings["cpus"]
        if type(cpus) is not int or not 1 <= cpus <= 256:
            raise ValueError("cpus must be an integer between 1 and 256")
        result.options["cpus"] = cpus
    if "memory" in settings:
        memory = settings["memory"]
        if (not isinstance(memory, str) or not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", memory)
                or (memory.endswith("m") and int(memory[:-1]) < 512)):
            raise ValueError("memory must be at least 512m (for example 8g)")
        result.options["memory"] = memory

    mcp = settings.get("mcp", [])
    if (not isinstance(mcp, list) or len(mcp) > 16 or
            any(not isinstance(item, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", item)
                for item in mcp) or len(mcp) != len(set(mcp))):
        raise ValueError("mcp must list unique existing host-registered server names")
    result.mcp = tuple(name for name in mcp if name != "context7")

    directories = settings.get("readOnlyWorkspaces", [])
    if not isinstance(directories, list) or len(directories) > 16:
        raise ValueError("readOnlyWorkspaces must list at most 16 directories")
    previous = []
    for value in directories:
        path = literal_path(value).resolve(strict=True)
        literal_path(str(path))
        if not path.is_dir():
            raise ValueError("additional workspace must be an existing directory")
        safe_windows_root(path)
        # Disallow a mount that re-exposes primary data, the owner config,
        # launcher, or host executables. Never implicitly share all of HOME.
        if (home.resolve().is_relative_to(path) or
                any(overlap(path, other) for other in (root, config, *protected, *previous))):
            raise ValueError("additional workspace overlaps primary, protected host paths, or another workspace")
        previous.append(path)
        result.workspaces.append({"path": str(path), "readOnly": True})

    if result.clone or result.options or result.workspaces or result.mcp or result.flags or result.lane_aliases:
        if overlap(config, root) or any(root.is_relative_to(path) or path.is_relative_to(root)
                                        for path in protected):
            raise ValueError("project configuration and launcher tools must live outside the mounted workspace")
    return result


def write_overlay(config, profile):
    """Stable content-addressed overlay, outside all mounted workspaces."""
    document = profile.native()
    if len(document) == 1:
        return None
    content = (canonical(document) + "\n").encode("ascii")
    base = config.resolve()
    directory = base / "project-envs"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if is_link(directory) or directory.resolve() != directory:
        raise ValueError("project-envs must be a real host configuration directory")
    path = directory / (hashlib.sha256(content).hexdigest() + ".sbxenv.yaml")
    if os.path.lexists(path):
        if is_link(path) or not path.is_file() or path.read_bytes() != content:
            raise ValueError("generated project environment changed; inspect it before continuing")
        return path
    # Concurrent launches use identical bytes and a stable path. Never expose
    # a partially written configuration to SBX.
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path
