#!/usr/bin/env python3
"""Shared host launcher for native SBX on Unix and Windows."""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

from host_tools import executable
from audit_support import is_link
from git_workspace import UnsafeMetadata, discover, reject_git_routing_env, safe_windows_root
from project_profiles import FEATURE_KEYS, load, valid_lane, write_overlay

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
PERSONAL = {"claude", "codex", "opencode", "antigravity", "junie"}
CLIENT = {"claude", "copilot"}
FEATURES = (
    ("SBX_AUTO_PORTS", "auto-ports", "-ports"),
    ("SBX_PERSISTENT_CACHE", "persistent-cache", "-cache"),
    ("SBX_DOTNET", "dotnet", "-dotnet"),
    ("SBX_JAVA", "java", "-java"),
    ("SBX_GAMEDEV", "gamedev", "-gamedev"),
    ("SBX_GODOT", "godot", "-godot"),
)


class LaunchError(Exception):
    def __init__(self, message, status=2):
        super().__init__(message)
        self.status = status


def inform(message):
    print(f"sbx-dev: {message}", file=sys.stderr, flush=True)


def python_command(path, *args):
    # Preserve the Unix Python PATH contract. PowerShell uses the same native
    # interpreter for launcher and helpers rather than resolving an alias.
    return [sys.executable if WINDOWS else "python3", str(ROOT / path), *map(str, args)]


def checked_output(argv):
    return subprocess.check_output(argv, text=True, encoding="utf-8").rstrip("\r\n")


def flag(key, default=False):
    value = os.environ.get(key, "1" if default else "0")
    if value not in {"0", "1"}:
        raise LaunchError(f"{key} must be 0 or 1")
    return value == "1"


class Session:
    def __init__(self, sbx, policy, repo, identity):
        self.sbx, self.policy, self.repo, self.identity = sbx, policy, repo, identity
        self.name = None
        self.started = False
        self.child = None
        self.interrupted = None
        self.handlers = {}

    def on_signal(self, number, _frame):
        self.interrupted = number
        if self.child is not None and not WINDOWS:
            # Unix traps can target the launcher alone. On Windows the console
            # delivers Ctrl+C/Ctrl+Break to the attached native child directly;
            # never emulate it with TerminateProcess or a second console event.
            try:
                self.child.send_signal(number)
            except ProcessLookupError:
                pass

    def install_handlers(self):
        for number in (signal.SIGINT, signal.SIGTERM, *([signal.SIGBREAK] if WINDOWS else [])):
            self.handlers[number] = signal.signal(number, self.on_signal)

    def restore_handlers(self):
        for number, handler in self.handlers.items():
            signal.signal(number, handler)

    def checkpoint(self):
        if self.interrupted is not None:
            raise LaunchError("interrupted", 128 + self.interrupted)

    def run(self, *args, capture=False, check=True):
        self.checkpoint()
        self.child = subprocess.Popen(
            [self.sbx, *args], stdout=subprocess.PIPE if capture else None,
            text=capture, encoding="utf-8" if capture else None,
        )
        try:
            # A signal can arrive between Popen and assignment.
            if self.interrupted is not None and not WINDOWS:
                try:
                    self.child.send_signal(self.interrupted)
                except ProcessLookupError:
                    pass
            if capture:
                output, _ = self.child.communicate()
            else:
                self.child.wait()
                output = None
            code = self.child.returncode
        finally:
            # Our signal handlers do not raise: never audit before child exit.
            if self.child.poll() is None:
                self.child.wait()
            self.child = None
        if not WINDOWS and code < 0:
            code = 128 - code
        if WINDOWS and code in {0xC000013A, -1073741510}:
            code = 130
        if check and code:
            raise subprocess.CalledProcessError(code, [self.sbx, *args])
        return output if capture else code

    def postflight(self, status):
        if self.policy is None:
            return status
        inform("checking Git metadata after session…")
        try:
            audit = subprocess.run(python_command("bin/audit-git.py", self.policy, self.repo, self.identity))
            audit_status = audit.returncode
        except OSError as error:
            inform(f"cannot run postflight audit: {error}")
            audit_status = 3
        if audit_status and self.started:
            try:
                stopped = subprocess.run([self.sbx, "stop", self.name], stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, check=False)
                if stopped.returncode:
                    inform(f"could not confirm sandbox {self.name} stopped; stop it manually before recovery")
            except OSError as error:
                inform(f"cannot stop sandbox: {error}")
            try:
                quarantined = subprocess.run(
                    python_command("bin/audit-git.py", self.policy, "--quarantine", self.repo),
                    stdout=subprocess.PIPE, text=True, encoding="utf-8", check=False,
                )
                if quarantined.returncode:
                    inform("quarantine incomplete; do not use host Git until metadata is inspected")
                if quarantined.stdout:
                    inform(f"Git metadata moved to:\n{quarantined.stdout.rstrip()}\n"
                           "Inspect it with trusted tools, then restore each entry to .git")
            except OSError as error:
                inform(f"cannot quarantine metadata: {error}")
        return status or audit_status


def worktrees_guard(repo, git):
    worktrees = repo / ".worktrees"
    if is_link(worktrees):
        raise LaunchError(".worktrees/ must be an untracked directory inside the repository", 3)
    command = [git, "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-C", str(repo)]
    tracked = subprocess.run([*command, "ls-files", "--", ".worktrees"], capture_output=True)
    if tracked.returncode or tracked.stdout:
        raise LaunchError(".worktrees/ must be an untracked directory inside the repository", 3)
    ignored = subprocess.run([*command, "check-ignore", "-q", "--", ".worktrees/.sbx-ignore-probe"])
    if ignored.returncode:
        raise LaunchError(".worktrees/ must be ignored by Git before launching", 3)
    worktrees.mkdir(exist_ok=True)
    if is_link(worktrees) or not worktrees.is_dir():
        raise LaunchError(".worktrees/ must be a real directory inside the repository", 3)


def standard_alias_features(agent, suffix):
    """Recognize the launcher's own ordinary names; never shadow different kits."""
    remaining = "-" + suffix
    if agent == "codex":
        if remaining != "-kit" and not remaining.startswith("-kit-"):
            return None
        remaining = remaining.removeprefix("-kit")
    selected = set()
    for key, _, part in FEATURES:
        if remaining.startswith(part):
            remaining = remaining.removeprefix(part)
            selected.add(FEATURE_KEYS[key])
    return selected if not remaining else None


def launch(session, agent, profile, config, workdir, argv, git, project, lane=""):
    repo = session.repo
    if project.clone and workdir != repo:
        raise LaunchError("clone mode requires the main checkout, not a linked worktree")
    worktrees_guard(repo, git)
    slug = re.sub(r"[^a-z0-9.-]+", "-", re.sub(r"[A-Z]", lambda m: m[0].lower(), repo.name).replace("_", "-")).strip("-") or "project"
    if WINDOWS:
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "project"
    identity_path = os.path.normcase(str(repo)) if WINDOWS else str(repo)
    digest = hashlib.sha256(os.fsencode(identity_path)).hexdigest()[:8]
    prefix = f"client-{agent}" if profile == "client" else agent
    name = f"{prefix}-{slug}-{digest}"
    if profile == "personal" and agent == "codex":
        name += "-kit"
    agent_env = ROOT / f"env/{profile}/{agent}.sbxenv.yaml"
    if not agent_env.is_file():
        raise LaunchError(f"missing environment: {agent_env}")
    files = [str(agent_env), str(ROOT / "env/common.sbxenv.yaml")]
    selected = {key: flag(key, project.flags.get(key, False)) for key, _, _ in FEATURES}
    game_kit = selected["SBX_GAMEDEV"] or selected["SBX_GODOT"]
    if game_kit and profile != "personal":
        raise LaunchError("SBX_GAMEDEV and SBX_GODOT require the personal profile")
    if selected["SBX_GODOT"] and not selected["SBX_DOTNET"]:
        if "SBX_DOTNET" in os.environ or "SBX_DOTNET" in project.flags:
            raise LaunchError("SBX_GODOT requires .NET; remove the explicit dotnet opt-out")
        selected["SBX_DOTNET"] = True
    enabled_features = set()
    for key, feature, suffix in FEATURES:
        if selected[key]:
            enabled_features.add(FEATURE_KEYS[key])
            files.append(str(ROOT / f"env/features/{feature}.sbxenv.yaml"))
            name += suffix
    overlay = config / f"{profile}.sbxenv.yaml"
    if overlay.is_file():
        files.append(str(overlay))
    generated = write_overlay(config, project)
    if generated is not None:
        files.append(str(generated))
    if project.clone:
        name += "-clone"
    tag = project.tag()
    name += tag
    if lane:
        alias = project.lane_aliases.get(agent, {}).get(lane)
        if alias is not None:
            # The owner may opt into an existing historical suffix, but the
            # launcher must not erase a distinct clone/resource/mount/MCP identity.
            if project.clone or tag:
                raise LaunchError("laneAliases cannot reuse a legacy name with clone or resource/mount/MCP settings")
            if enabled_features != set(alias["features"]):
                raise LaunchError("laneAliases features do not match the enabled feature flags")
            ordinary = standard_alias_features(agent, alias["suffix"])
            if ordinary is not None and ordinary != enabled_features:
                raise LaunchError("laneAliases suffix belongs to different standard features")
            name = f"{prefix}-{slug}-{digest}-{alias['suffix']}"
            if len(name) > 63:
                raise LaunchError("explicit legacy lane alias exceeds the native sandbox name limit")
        else:
            lane_suffix = f"-lane-{lane}"
            name += lane_suffix
            suffix = name[len(prefix) + len(slug) + 1:]
            if len(prefix) + 2 + len(suffix) > 63:
                # Preserve the project digest and readable lane, compacting
                # only the configuration identity for large combinations.
                features = suffix[len(digest) + 1:-len(lane_suffix)]
                config_digest = hashlib.sha256(features.encode("ascii")).hexdigest()[:12]
                name = f"{prefix}-{slug}-{digest}-cfg-{config_digest}{lane_suffix}"
    args = ["--env-arg", f"workspace={repo}"]
    if game_kit and not lane and len(name) - len(slug) + 1 > 63:
        config_digest = hashlib.sha256(name[len(prefix) + len(slug) + 1:].encode("ascii")).hexdigest()[:12]
        name = f"{prefix}-{slug}-{digest}-cfg-{config_digest}"
    if WINDOWS or project.clone or tag or lane or game_kit:
        # Native SBX limits names to 63 ASCII characters. Keep legacy Unix
        # identities untouched unless this is a new project/clone identity.
        suffix = name[len(prefix) + len(slug) + 1:]
        slug = slug[:63 - len(prefix) - 1 - len(suffix)].rstrip(".-") or "p"
        name = f"{prefix}-{slug}{suffix}"
    if profile == "client" and agent == "claude":
        for key, arg in (("ANTHROPIC_VERTEX_PROJECT_ID", "vertexProject"), ("CLOUD_ML_REGION", "vertexRegion")):
            value = os.environ.get(key)
            if not value:
                raise LaunchError(f"Set {key} for client Claude Vertex")
            args += ["--env-arg", f"{arg}={value}"]
    progress = ["--no-progress"] if flag("SBX_NO_PROGRESS") else []
    session.name = name
    session.checkpoint()
    session.started = True
    session.run("env", "run", *files, "--name", name, "--detach", *args)
    if session.run("mcp", "load", "context7", "--sandbox", name, check=False):
        inform("failed to attach Context7; check 'sbx mcp inspect context7' and 'sbx mcp auth status context7'.")
        inform("if unregistered, register it once with 'sbx mcp add context7 --url https://mcp.context7.com/mcp'.")
        return 1
    for server in project.mcp:
        if session.run("mcp", "load", server, "--sandbox", name, check=False):
            inform(f"failed to attach project MCP {server}; check the existing host registration")
            return 1
    work = []
    if workdir != repo:
        work = ["--workdir", workdir.relative_to(repo).as_posix() if WINDOWS else str(workdir)]
    if agent == "junie" or (profile == "client" and agent == "claude"):
        session.checkpoint()
        if agent == "junie":
            if not any(a in {"--brave", "--no-brave"} or a.startswith("--brave=") for a in argv):
                argv = ["--brave", *argv]
            placeholder = checked_output(python_command("workloads/junie-dev/token-placeholder.py", name))
            variable = f"JUNIE_API_KEY={placeholder}"
            agent_args = ["junie", *argv]
        else:
            placeholder = checked_output(python_command("workloads/claude-dev/token-placeholder.py", name, os.environ["CLOUD_ML_REGION"]))
            variable = f"ANTHROPIC_AUTH_TOKEN={placeholder}"
            agent_args = ["claude", "--dangerously-skip-permissions", *argv]
        if WINDOWS and work:
            # env exec uses an absolute guest working directory. Query the
            # actual default workspace; never guess a drive-to-Linux mapping.
            guest = session.run("exec", name, "pwd", capture=True).strip()
            if not guest.startswith("/") or "\n" in guest or "\r" in guest:
                raise LaunchError("cannot determine sandbox workspace directory", 3)
            work[1] = guest.rstrip("/") + "/" + work[1]
        tty = ["-it"] if sys.stdin.isatty() and sys.stdout.isatty() else []
        return session.run("env", "exec", "--name", name, *args, "--env", variable,
                           *progress, *work, *tty, *files, "--", *agent_args)
    return session.run("run", "--name", name, *progress, *work, *(["--", *argv] if argv else []))


def main(argv):
    try:
        if not argv:
            raise LaunchError("usage: sbx-dev <claude|codex|opencode|antigravity|junie|copilot> [agent args...]")
        agent, *agent_args = argv
        home = Path(os.environ.get("HOME") or Path.home())
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "docker-sandboxes"
        profile = os.environ.get("SBX_PROFILE")
        if not profile and (config / "profile").is_file():
            profile = re.sub(r"\s+", "", (config / "profile").read_text())
        profile = profile or "personal"
        if WINDOWS and profile != "personal":
            raise LaunchError("native Windows currently supports only the personal profile")
        if agent not in {"personal": PERSONAL, "client": CLIENT}.get(profile, ()):
            raise LaunchError(f"agent '{agent}' is not enabled in profile '{profile}'")
        lane = os.environ.get("SBX_LANE", "")
        if lane and (not valid_lane(lane) or profile != "personal"):
            raise LaunchError("SBX_LANE must be 1–16 lowercase ASCII letters/digits with single hyphens, and is personal-profile only")
        mode = os.environ.get("SBX_GIT_AUDIT") or "off"
        policies = {"off": None, "compatible": "--allow-integrations", "strict": "--strict"}
        if mode not in policies:
            raise LaunchError("SBX_GIT_AUDIT must be off, compatible or strict")
        policy = policies[mode]
        if WINDOWS:
            os.environ["PYTHONIOENCODING"] = "utf-8"
        sbx, git = executable("sbx"), executable("git")
        version = subprocess.check_output([sbx, "version", "--json"])
        subprocess.run(python_command("bin/check-sbx-version.py"), input=version, check=True)
        subprocess.run(python_command("bin/check-kit-host-policy.py", agent), check=True)
        os.environ.setdefault("SBX_KIT_BUILDER", "sandbox")
        if policy is None:
            # Trust the selected checkout, but keep the workspace routing checks.
            # Do not scan unrelated worktrees or invoke the recursive audit helper.
            try:
                reject_git_routing_env()
                repo, workdir = discover(allow_linked=True)
                safe_windows_root(repo)
            except (UnsafeMetadata, OSError, ValueError) as error:
                raise LaunchError(str(error), 3) from error
            identity = None
        else:
            inform("checking Git metadata before launch…")
            root, identity, work = json.loads(checked_output(python_command("bin/audit-git.py", policy, "--discover-launch")))
            repo, workdir = Path(root), Path(work)
        if WINDOWS:
            if not re.fullmatch(r"[A-Za-z]:", repo.drive):
                raise LaunchError("use a local Windows drive, not UNC/WSL paths", 3)
            if any(path.is_relative_to(repo) for path in (ROOT, Path(sbx).resolve(), Path(git).resolve(), Path(sys.executable).resolve(), config.resolve())):
                raise LaunchError("launcher, configuration and host executables must be outside the sandbox workspace", 3)
        try:
            project = load(config, repo, home, (ROOT.resolve(), Path(sbx).resolve(),
                           Path(git).resolve(), Path(sys.executable).resolve()), profile == "personal")
        except (ValueError, OSError, UnsafeMetadata) as error:
            raise LaunchError(str(error), 3) from error
        session = Session(sbx, policy, repo, identity)
        session.install_handlers()
        status = 1
        try:
            status = launch(session, agent, profile, config, workdir, agent_args, git, project, lane)
        except LaunchError as error:
            inform(error)
            status = error.status
        except subprocess.CalledProcessError as error:
            status = error.returncode
        except (OSError, ValueError) as error:
            inform(error)
        finally:
            try:
                status = session.postflight(status)
            finally:
                session.restore_handlers()
        return status
    except LaunchError as error:
        inform(error)
        return error.status
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (OSError, ValueError) as error:
        inform(error)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
