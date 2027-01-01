"""Native Windows offline coverage. SBX itself is replaced by an executable stub."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_behavior

ROOT = test_behavior.ROOT


class WindowsTests(test_behavior.LauncherTests):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.build.cleanup)
        cls.stub = Path(cls.build.name) / "sbx.exe"
        subprocess.run(["go", "build", "-o", str(cls.stub),
                        str(ROOT / "tests/fixtures/sbx-host-stub.go")], check=True)

    def setUp(self):
        super().setUp()
        script = self.tools / "sbx"
        script = script.rename(self.tools / "sbx.py")
        shutil.copyfile(self.stub, self.tools / "sbx.exe")
        self.environ.update(SBX_TEST_SCRIPT=str(script), SBX_TEST_PYTHON=sys.executable,
                            PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        # Host Git and Python need UTF-8 for Unicode worktree routes.
        self.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + self.environ["PATH"]

    def launch(self, agent="codex", args=(), env=None, cwd=None, launcher=None):
        values = self.environ | (env or {})
        alias = "agy" if agent == "antigravity" else agent
        values.update(SBX_TEST_LAUNCHER=str(launcher or ROOT / f"bin/{alias}-sbx.ps1"),
                      SBX_TEST_ARGS=json.dumps(list(args)))
        # Pass data, not a quoted command string assembled from user arguments.
        return subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
             "$agentArgs = ConvertFrom-Json -NoEnumerate $env:SBX_TEST_ARGS; "
             "& $env:SBX_TEST_LAUNCHER @agentArgs; exit $LASTEXITCODE"],
            cwd=cwd or self.repo, env=values, capture_output=True, text=True, encoding="utf-8",
        )

    def junction(self, link, target):
        result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.addCleanup(lambda: link.rmdir() if os.path.lexists(link) else None)

    def test_windows_personal_agents_and_client_refusal(self):
        for agent in ("claude", "codex", "opencode", "antigravity", "junie"):
            with self.subTest(agent=agent):
                self.reset_log()
                result = self.launch(agent)
                self.assertEqual(result.returncode, 0, result.stderr)
                provision = self.operation(["env", "run"])["argv"]
                self.assertIn(str(ROOT / f"env/personal/{agent}.sbxenv.yaml"), provision)
                self.assertNotIn("--force", provision)
                self.assertNotIn("--auto-approve", provision)
        self.reset_log()
        result = self.launch("claude", env={"SBX_PROFILE": "client"})
        self.assert_no_launch(result)
        self.assertIn("only the personal profile", result.stderr)

    def test_windows_workspace_relative_worktree(self):
        self.commit_all()
        linked = self.repo / ".worktrees" / "Łucja review"
        self.git("worktree", "add", "--relative-paths", "-qb", "topic", str(linked))
        result = self.launch(cwd=linked)
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.operation(["run"])["argv"]
        self.assertEqual(run[run.index("--workdir") + 1], ".worktrees/Łucja review")
        self.assertIn("workspace=" + str(self.repo), self.operation(["env", "run"])["argv"])
        first = self.operation(["env", "run"])["argv"]
        self.reset_log()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        second = self.operation(["env", "run"])["argv"]
        self.assertEqual(first[first.index("--name") + 1], second[second.index("--name") + 1])

    def test_windows_rejects_junction_as_worktree_directory(self):
        target = self.base / "outside"
        target.mkdir()
        self.junction(self.repo / ".worktrees", target)
        for mode in ("strict", "off"):
            with self.subTest(mode=mode):
                self.reset_log()
                self.assert_no_launch(self.launch(env={"SBX_GIT_AUDIT": mode}))
        self.assertTrue(target.is_dir())

    def test_windows_rejects_metadata_junction(self):
        target = self.base / "outside"
        target.mkdir()
        self.junction(self.repo / ".git" / "external", target)
        result = self.launch()
        self.assert_no_launch(result)
        self.assertIn("reparse point", result.stderr)

    def test_windows_case_insensitive_metadata_config(self):
        config = self.repo / ".git" / "config"
        saved = config.with_name("config-tmp")
        config.rename(saved)
        uppercase = config.with_name("CONFIG")
        saved.rename(uppercase)
        with uppercase.open("a", encoding="utf-8") as file:
            file.write("\n[core]\nfsmonitor = attack\n")
        self.assertIn("CONFIG", [p.name for p in config.parent.iterdir()])
        result = self.launch()
        self.assert_no_launch(result)
        self.assertIn("core.fsmonitor", result.stderr)

    def test_windows_argv_quotes_and_unicode(self):
        args = ["", 'embedded "quotes"', "C:\\folder with spaces\\", "Łucja", "--", "--name=literal"]
        result = self.launch(args=args)
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.operation(["run"])["argv"]
        self.assertEqual(run[run.index("--") + 1:], args)

    def test_windows_quarantine_does_not_follow_source_junction(self):
        nested = self.repo / ".worktrees" / "nested"
        nested.mkdir(parents=True)
        outside = self.base / "external repo"
        outside.mkdir()
        for repo in (outside, nested):
            self.git("init", "-q", "--template=", cwd=repo)
        self.junction(nested / "source-link", outside)
        target = self.repo / ".git/hooks/pre-commit"
        result = self.launch(env={"SBX_TEST_MUTATION_STAGE": "run",
                                  "SBX_TEST_MUTATIONS": json.dumps([[str(target), "attack"]])})
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.repo / ".git").exists())
        self.assertFalse((nested / ".git").exists())
        self.assertTrue((outside / ".git").is_dir())
        self.assertEqual(list(outside.glob(".git.sbx-quarantine-*")), [])

    def test_windows_junie_worktree_uses_guest_workspace(self):
        self.commit_all()
        linked = self.repo / ".worktrees" / "topic"
        self.git("worktree", "add", "--relative-paths", "-qb", "topic", str(linked))
        result = self.launch("junie", cwd=linked)
        self.assertEqual(result.returncode, 0, result.stderr)
        command = self.operation(["env", "exec"])["argv"]
        self.assertEqual(command[command.index("--workdir") + 1], "/guest/project/.worktrees/topic")


# Reuse cross-platform behavior cases, but do not pretend Unix signal/symlink
# fixtures or client Vertex are native Windows tests.
def load_tests(loader, tests, pattern):
    if os.name != "nt":
        return unittest.TestSuite()
    names = [name for name in dir(WindowsTests) if name.startswith("test_windows_")]
    names += [
        "test_supported_version_floor_and_newer_releases",
        "test_updated_kit_host_access_fails_closed_before_provision",
        "test_environment_provisioning_detaches_with_interactive_approval",
        "test_host_registered_context7_is_loaded_after_provision_before_agent",
        "test_failed_context7_attachment_never_launches_agent",
        "test_invalid_no_progress_never_provisions",
        "test_project_lane_identity_and_worktree_routing",
        "test_project_lane_maximum_identity_preserves_configs",
        "test_project_lane_invalid_never_provisions",
        "test_project_lane_alias_preserves_existing_name",
        "test_project_lane_alias_invalid_never_provisions",
        "test_project_lane_alias_cannot_shadow_different_standard_features",
        "test_project_profile_applies_native_settings_and_reuses_identity",
        "test_project_profile_flags_explicit_override_and_opt_out",
        "test_project_profile_exact_repository_identity",
        "test_clone_mode_uses_distinct_identity_and_native_workspace",
        "test_clone_mode_refuses_linked_worktree",
        "test_maximum_project_suffix_keeps_native_name_valid",
        "test_project_generated_overlay_tamper_fails_before_provision",
        "test_project_config_rejects_unknown_fields_and_invalid_values",
        "test_project_config_refuses_config_in_mounted_worktree",
        "test_failed_project_mcp_does_not_attach_agent",
        "test_java_opt_in_uses_separate_sandbox",
        "test_project_game_kits_compose_and_respect_opt_out",
        "test_project_game_kits_invalid_and_long_names",
        "test_dotnet_opt_in_uses_separate_sandbox",
        "test_name_is_valid_deterministic_and_same_on_attach",
        "test_unignored_worktrees_fail_without_creating_directory",
        "test_tracked_worktrees_cannot_be_hidden_by_ignore_rule",
        "test_linked_worktree_outside_main_workspace_is_rejected",
        "test_default_and_explicit_off_skip_audit_and_quarantine",
        "test_off_failed_provision_preserves_exit_code_without_quarantine",
        "test_off_still_refuses_selected_quarantine",
        "test_off_still_rejects_git_routing_env",
        "test_default_linked_worktree_keeps_main_sandbox_identity",
        "test_compatible_policy_accepts_repository_integrations_without_running_them",
        "test_compatible_postflight_accepts_repository_integration_changes",
        "test_invalid_git_audit_policy_fails_before_launch",
        "test_agent_argv_preserves_empty_strings_and_literal_shell_syntax",
        "test_environment_failure_never_attaches",
        "test_junie_uses_native_secret_instead_of_forwarding_host_key",
        "test_post_audit_runs_on_failure_and_preserves_child_exit_status",
        "test_post_audit_rejects_replacement_git_directory",
        "test_failed_post_audit_stops_sandbox_and_quarantines_git_metadata",
        "test_preflight_failure_never_quarantines",
    ]
    return unittest.TestSuite(WindowsTests(name) for name in names)
