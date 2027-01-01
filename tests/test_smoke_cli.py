"""Run the real smoke orchestration against the native SBX CLI contract."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
NAME = "smoke-personal-codex-0123456789"


class SmokeCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="sbx smoke cli ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.tools = self.base / "tools"
        self.tools.mkdir()
        self.log = self.base / "commands.jsonl"
        self.state = self.base / "state.json"
        self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
        # Control only the random name, so an occupied-name fixture can be exact.
        (self.tools / "uuid.py").write_text(
            'from types import SimpleNamespace\ndef uuid4():\n    return SimpleNamespace(hex="0123456789abcdef")\n'
        )
        stub = self.tools / "sbx"
        stub.write_text("#!/usr/bin/env python3\n" + '''import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["SBX_TEST_LOG"], "a") as stream:
    stream.write(json.dumps(args) + "\\n")
if "--detached" in args or "--auto-approve" in args:
    sys.exit("removed SBX flag")
path = Path(os.environ["SBX_TEST_STATE"])
state = json.loads(path.read_text())
name = "smoke-personal-codex-0123456789"
scenario = os.environ.get("SBX_TEST_SCENARIO", "normal")
if args == ["version", "--json"]:
    print(os.environ.get("SBX_TEST_VERSION") or json.dumps({"client": {"version": "v0.57.0"}}))
    sys.exit(0)
if args[:2] == ["settings", "get"]:
    setting = {"browser.enabled": "SBX_TEST_BROWSER", "ssh.agentForwardingEnabled": "SBX_TEST_SSH", "secret.allowPlaintextHTTP": "SBX_TEST_PLAINTEXT"}[args[2]]
    value = os.environ.get(setting, "none" if args[2] == "secret.allowPlaintextHTTP" else "false")
    if value == "error":
        sys.exit(23)
    print(value)
    sys.exit(0)
if args == ["ls", "--json"]:
    if state.get("removal_succeeded") and scenario == "post-remove-inventory-error":
        print("[]")
        sys.exit(23)
    elif state.get("removal_succeeded") and scenario == "post-remove-inventory-malformed":
        print(os.environ["SBX_TEST_INVENTORY"])
    elif state.get("removal_failed") and scenario == "create-fails-inventory-error":
        print("[]")
        sys.exit(23)
    elif state.get("removal_failed") and scenario == "create-fails-inventory-malformed":
        print(os.environ["SBX_TEST_INVENTORY"])
    elif scenario == "malformed":
        print(os.environ["SBX_TEST_INVENTORY"])
    else:
        occupied = scenario == "occupied" or state["exists"]
        print(json.dumps([{"name": name}] if occupied else []))
elif args == ["daemon", "logs", "--tail", "200"]:
    print("private diagnostics fixture")
    if scenario == "check-fails-daemon-fails":
        sys.exit(23)
elif args[:2] == ["env", "run"]:
    if "--detach" not in args or "--force" not in args:
        sys.exit("smoke provisioning requires --detach --force")
    if args[args.index("--name") + 1] != name:
        sys.exit("unexpected sandbox name")
    workspace = next(arg.removeprefix("workspace=") for arg in args if arg.startswith("workspace="))
    if not Path(workspace, ".git").is_dir():
        sys.exit("workspace was not initialized")
    state["workspace"] = workspace
    if scenario.startswith("create-fails-"):
        if scenario == "create-fails-retained":
            state.update(exists=True, running=True)
        path.write_text(json.dumps(state))
        sys.exit(17)
    if not state["exists"]:
        state["generation"] += 1
    state.update(exists=True, running=True)
elif args[:3] == ["mcp", "load", "context7"]:
    if args != ["mcp", "load", "context7", "--sandbox", name] or not state["running"]:
        sys.exit("cannot attach Context7 to missing or stopped sandbox")
    if scenario == "mcp-load-fails":
        sys.exit(23)
    state["context7_generation"] = state["generation"]
elif args == ["stop", name]:
    if not state["running"]:
        sys.exit("cannot stop a sandbox that is not running")
    state["running"] = False
elif args[:2] == ["env", "rm"]:
    if "--force" not in args or args[args.index("--name") + 1] != name:
        sys.exit("unexpected removal")
    if not state["exists"] or scenario == "create-fails-retained":
        state["removal_failed"] = True
        path.write_text(json.dumps(state))
        sys.exit(1)
    if scenario != "retained":
        state.update(exists=False, running=False)
    state["removal_succeeded"] = True
elif args[:3] == ["exec", "-i", name]:
    if not state["running"] or state.get("context7_generation") != state["generation"] or args[3:6] != ["/opt/sbx-dev/serena/bin/python", "-", "codex"]:
        sys.exit("unexpected infrastructure check")
    sys.stdin.read()
    if scenario == "exec-unavailable":
        print("sandbox not found", file=sys.stderr)
        sys.exit(125)
    if scenario in ("check-fails", "check-fails-daemon-fails"):
        sys.exit(1)
elif args[:3] == ["exec", name, "codex"]:
    if scenario == "model-unavailable":
        sys.exit(125)
    sys.exit(1)
else:
    sys.exit("unexpected SBX command: " + repr(args))
path.write_text(json.dumps(state))
''')
        stub.chmod(0o755)
        self.environ = dict(os.environ)
        for key in ("XDG_CONFIG_HOME", "SBX_SMOKE_KEEP_ON_FAILURE", "SBX_SMOKE_MODEL", "SBX_TEST_SCENARIO", "SBX_TEST_INVENTORY", "SBX_TEST_VERSION", "SBX_AUTO_PORTS", "SBX_DOTNET", "SBX_GODOT", "SBX_GAMEDEV", "SBX_JAVA", "SBX_PERSISTENT_CACHE", "SBX_SMOKE_DAEMON_LOGS", "SBX_TEST_BROWSER", "SBX_TEST_SSH", "SBX_TEST_PLAINTEXT"):
            self.environ.pop(key, None)
        self.environ.update(
            HOME=str(self.base / "home"),
            PATH=str(self.tools) + os.pathsep + os.environ["PATH"],
            PYTHONPATH=str(self.tools),
            TMPDIR=str(self.base),
            SBX_PROFILE="personal",
            SBX_SMOKE_LOG_DIR=str(self.base / "logs"),
            SBX_TEST_LOG=str(self.log),
            SBX_TEST_STATE=str(self.state),
        )

    def run_smoke(self, **env):
        return subprocess.run(
            ["bash", str(ROOT / "tests/smoke.sh"), "codex"],
            env=self.environ | env, text=True, capture_output=True, timeout=30,
        )

    def raw_calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [call for call in self.raw_calls()
                if call != ["version", "--json"] and call[:2] != ["settings", "get"]]

    def test_updated_codex_smoke_refuses_unverified_host_permissions(self):
        for extra in ({"SBX_TEST_BROWSER": "true"}, {"SBX_TEST_SSH": "true"}, {"SBX_TEST_SSH": "error"}):
            with self.subTest(extra=extra):
                self.log.unlink(missing_ok=True)
                result = self.run_smoke(**extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.calls(), [])
                self.assertTrue(any(call[:2] == ["settings", "get"] for call in self.raw_calls()))

    def test_opt_in_daemon_logs_on_failure_are_private_and_best_effort(self):
        for scenario in ("check-fails", "check-fails-daemon-fails"):
            with self.subTest(scenario=scenario):
                self.log.unlink(missing_ok=True)
                self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
                result = self.run_smoke(SBX_TEST_SCENARIO=scenario, SBX_SMOKE_DAEMON_LOGS="1")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(["daemon", "logs", "--tail", "200"], self.calls())
                log = Path(self.environ["SBX_SMOKE_LOG_DIR"])
                files = list(log.glob("daemon.*"))
                self.assertEqual(len(files), 1)
                for file in files:
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                    self.assertIn("private diagnostics fixture", file.read_text())
                    file.unlink()
                self.assertFalse(json.loads(self.state.read_text())["exists"])

    def test_opt_in_daemon_logs_not_collected_on_success(self):
        result = self.run_smoke(SBX_SMOKE_DAEMON_LOGS="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(["daemon", "logs", "--tail", "200"], self.calls())

    def test_optional_auto_ports_survives_full_lifecycle_and_cleanup(self):
        result = self.run_smoke(SBX_AUTO_PORTS="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        feature = str(ROOT / "env/features/auto-ports.sbxenv.yaml")
        for call in self.calls():
            if call[:2] in (["env", "run"], ["env", "rm"]):
                self.assertEqual(call.count(feature), 1, call)

    def test_java_opt_in_composes_and_checks_each_stage(self):
        result = self.run_smoke(SBX_JAVA="1", SBX_DOTNET="1", SBX_PERSISTENT_CACHE="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        feature = str(ROOT / "env/features/java.sbxenv.yaml")
        for call in self.calls():
            if call[:2] in (["env", "run"], ["env", "rm"]):
                self.assertEqual(call.count(feature), 1, call)
            if call[:2] == ["exec", "-i"]:
                self.assertEqual(call[-5], "1")

    def test_java_disabled_and_invalid(self):
        result = self.run_smoke(SBX_JAVA="0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        feature = str(ROOT / "env/features/java.sbxenv.yaml")
        for call in self.calls():
            self.assertNotIn(feature, call)
            if call[:2] == ["exec", "-i"]:
                self.assertEqual(call[-5], "0")

    def test_invalid_java_opt_in_never_provisions(self):
        result = self.run_smoke(SBX_JAVA="yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(call[:2] == ["env", "run"] for call in self.calls()))

    def test_game_kits_check_each_stage(self):
        result = self.run_smoke(SBX_GODOT="1", SBX_GAMEDEV="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for call in self.calls():
            if call[:2] in (["env", "run"], ["env", "rm"]):
                for kit in ("dotnet", "gamedev", "godot"):
                    self.assertEqual(call.count(str(ROOT / f"env/features/{kit}.sbxenv.yaml")), 1)
            if call[:2] == ["exec", "-i"]:
                self.assertEqual(call[-7:-5], ["1", "1"])
                self.assertEqual(call[-4], "1")

    def test_dotnet_opt_in_composes_and_checks_each_stage(self):
        result = self.run_smoke(SBX_DOTNET="1", SBX_PERSISTENT_CACHE="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        feature = str(ROOT / "env/features/dotnet.sbxenv.yaml")
        for call in self.calls():
            if call[:2] in (["env", "run"], ["env", "rm"]):
                self.assertEqual(call.count(feature), 1, call)
            if call[:2] == ["exec", "-i"]:
                self.assertEqual(call[-4], "1")

    def test_optional_cache_composes_and_is_checked_in_each_lifecycle_stage(self):
        result = self.run_smoke(SBX_PERSISTENT_CACHE="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        feature = str(ROOT / "env/features/persistent-cache.sbxenv.yaml")
        for call in self.calls():
            if call[:2] in (["env", "run"], ["env", "rm"]):
                self.assertEqual(call.count(feature), 1, call)
            if call[:2] == ["exec", "-i"]:
                self.assertEqual(call[-3], "1")
        self.assertIn("retains kit volumes", result.stderr)

    def test_invalid_cache_opt_in_never_provisions(self):
        result = self.run_smoke(SBX_PERSISTENT_CACHE="yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(call[:2] == ["env", "run"] for call in self.calls()))

    def test_optional_auto_ports_rejects_invalid_value_before_creation(self):
        result = self.run_smoke(SBX_AUTO_PORTS="yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SBX_AUTO_PORTS must be 0 or 1", result.stderr)
        self.assertFalse(any(call[:2] == ["env", "run"] for call in self.calls()))

    def test_fresh_restart_recreation_and_final_cleanup_use_048_contract(self):
        result = self.run_smoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls()
        self.assertEqual([call[:2] for call in calls], [
            ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["exec", "-i"],
            ["stop", NAME], ["env", "run"], ["exec", "-i"],
            ["env", "rm"], ["ls", "--json"], ["env", "run"], ["mcp", "load"],
            ["exec", "-i"], ["env", "rm"],
        ])
        checks = [call for call in calls if call[:2] == ["exec", "-i"]]
        self.assertEqual([call[-2] for call in checks], ["fresh", "restarted", "recreated"])
        # A loaded global MCP is retained on restart, but must be re-attached after recreation.
        self.assertEqual([call for call in calls if call[:2] == ["mcp", "load"]],
                         [["mcp", "load", "context7", "--sandbox", NAME]] * 2)
        for call in calls:
            if call[:2] == ["env", "run"]:
                self.assertIn("--detach", call)
                self.assertIn("--force", call)
                self.assertIn(str(ROOT / "env/personal/codex.sbxenv.yaml"), call)
                self.assertIn(str(ROOT / "env/common.sbxenv.yaml"), call)
        state = json.loads(self.state.read_text())
        self.assertEqual(state["generation"], 2)
        self.assertFalse(state["exists"])
        self.assertFalse(Path(state["workspace"]).exists())
        self.assertIn("smoke: PASS personal/codex", result.stdout)

    def test_context7_load_failure_blocks_smoke_and_cleans_disposable_sandbox(self):
        result = self.run_smoke(SBX_TEST_SCENARIO="mcp-load-fails")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("smoke: fresh Context7 attach failed", result.stderr)
        self.assertEqual([call[:2] for call in self.calls()], [
            ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["env", "rm"],
        ])
        state = json.loads(self.state.read_text())
        self.assertFalse(state["exists"])
        self.assertFalse(Path(state["workspace"]).exists())

    def test_malformed_inventory_never_creates_or_removes_a_sandbox(self):
        for inventory in ('not-json', 'null', '{}', '{"sandboxes": []}', '[{}]', '[null]', '[{"name": 42}]'):
            with self.subTest(inventory=inventory):
                self.log.unlink(missing_ok=True)
                result = self.run_smoke(SBX_TEST_SCENARIO="malformed", SBX_TEST_INVENTORY=inventory)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.calls(), [["ls", "--json"]])

    def test_creation_failure_cleans_workspace_when_failed_removal_confirms_absence(self):
        result = self.run_smoke(SBX_TEST_SCENARIO="create-fails-absent")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        state = json.loads(self.state.read_text())
        self.assertFalse(state["exists"])
        self.assertFalse(Path(state["workspace"]).exists())
        self.assertEqual([call[:2] for call in self.calls()], [
            ["ls", "--json"], ["env", "run"], ["env", "rm"], ["ls", "--json"],
        ])
        self.assertIn("smoke: creation failed", result.stderr)
        self.assertNotIn("smoke: cleanup failed", result.stderr)

    def test_failed_removal_retains_workspace_when_sandbox_still_exists(self):
        result = self.run_smoke(SBX_TEST_SCENARIO="create-fails-retained")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual([call[:2] for call in self.calls()], [
            ["ls", "--json"], ["env", "run"], ["env", "rm"], ["ls", "--json"],
        ])
        state = json.loads(self.state.read_text())
        self.assertTrue(state["exists"])
        self.assertTrue(Path(state["workspace"]).is_dir())
        self.assertIn("smoke: cleanup failed", result.stderr)

    def test_failed_recovery_inventory_retains_workspace(self):
        cases = [
            {"SBX_TEST_SCENARIO": "create-fails-inventory-error"},
            *({"SBX_TEST_SCENARIO": "create-fails-inventory-malformed", "SBX_TEST_INVENTORY": inventory}
              for inventory in ('not-json', '{"sandboxes": []}', '[{}]')),
        ]
        for env in cases:
            with self.subTest(env=env):
                self.log.unlink(missing_ok=True)
                self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
                result = self.run_smoke(**env)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual([call[:2] for call in self.calls()], [
                    ["ls", "--json"], ["env", "run"], ["env", "rm"], ["ls", "--json"],
                ])
                self.assertTrue(Path(json.loads(self.state.read_text())["workspace"]).is_dir())
                self.assertIn("smoke: cleanup failed", result.stderr)

    def test_exec_start_failure_is_distinguished_from_a_failed_check(self):
        for scenario, message in (("exec-unavailable", f"smoke: fresh infrastructure check could not start in {NAME} (sbx exit 125"),
                                  ("check-fails", "smoke: fresh infrastructure check failed")):
            with self.subTest(scenario=scenario):
                self.log.unlink(missing_ok=True)
                self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
                result = self.run_smoke(SBX_TEST_SCENARIO=scenario)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual([call[:2] for call in self.calls()], [
                    ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["exec", "-i"], ["env", "rm"],
                ])
                self.assertFalse(Path(json.loads(self.state.read_text())["workspace"]).exists())

    def test_model_request_start_failure_is_distinguished_from_a_failed_request(self):
        for scenario, message in (("model-unavailable", f"smoke: fresh model request could not start in {NAME} (sbx exit 125"),
                                  ("model-fails", "smoke: fresh model request failed")):
            with self.subTest(scenario=scenario):
                self.log.unlink(missing_ok=True)
                self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
                result = self.run_smoke(SBX_TEST_SCENARIO=scenario, SBX_SMOKE_MODEL="1")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual([call[:2] for call in self.calls()], [
                    ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["exec", "-i"], ["exec", NAME], ["env", "rm"],
                ])
                self.assertFalse(Path(json.loads(self.state.read_text())["workspace"]).exists())

    def test_versions_below_the_floor_never_touch_sandboxes(self):
        for version in ("v0.49.2", "v0.50.0", "v0.50.1", "v0.51.0", "v0.53.0", "v0.54.0", "v0.54.1", "v0.55.0", "v0.55.1", "v0.55.2", "v0.55.3", "v0.56.0", "v0.56.1", "v0.57.0-rc5", "v0.56.0-rc2", "v0.55.2-rc2", "v0.55.0-rc4"):
            with self.subTest(version=version):
                self.log.unlink(missing_ok=True)
                result = self.run_smoke(SBX_TEST_VERSION=json.dumps({"client": {"version": version}}))
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Docker Sandboxes 0.57.0+ is required", result.stderr)
                self.assertEqual(self.raw_calls(), [["version", "--json"]])

    def test_occupied_name_never_removes_existing_sandbox(self):
        result = self.run_smoke(SBX_TEST_SCENARIO="occupied")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("AssertionError: smoke name occupied", result.stderr)
        self.assertEqual(self.calls(), [["ls", "--json"]])

    def test_retained_name_after_removal_is_not_recreated_or_removed_again(self):
        result = self.run_smoke(SBX_TEST_SCENARIO="retained")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("AssertionError: removed sandbox still present", result.stderr)
        self.assertEqual([call[:2] for call in self.calls()], [
            ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["exec", "-i"],
            ["stop", NAME], ["env", "run"], ["exec", "-i"],
            ["env", "rm"], ["ls", "--json"],
        ])
        state = json.loads(self.state.read_text())
        self.assertTrue(state["exists"])
        self.assertTrue(Path(state["workspace"]).is_dir())

    def test_failed_post_removal_inventory_retains_workspace_without_retrying_removal(self):
        cases = [
            {"SBX_TEST_SCENARIO": "post-remove-inventory-error"},
            *({"SBX_TEST_SCENARIO": "post-remove-inventory-malformed", "SBX_TEST_INVENTORY": inventory}
              for inventory in ('not-json', '{"sandboxes": []}', '[{}]')),
        ]
        for env in cases:
            with self.subTest(env=env):
                self.log.unlink(missing_ok=True)
                self.state.write_text(json.dumps({"exists": False, "running": False, "generation": 0}))
                result = self.run_smoke(**env)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                state = json.loads(self.state.read_text())
                self.assertFalse(state["exists"])
                self.assertTrue(Path(state["workspace"]).is_dir())
                self.assertEqual([call[:2] for call in self.calls()], [
                    ["ls", "--json"], ["env", "run"], ["mcp", "load"], ["exec", "-i"],
                    ["stop", NAME], ["env", "run"], ["exec", "-i"],
                    ["env", "rm"], ["ls", "--json"],
                ])


if __name__ == "__main__":
    unittest.main()
