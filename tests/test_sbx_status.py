"""Offline command contract tests. These do not launch SBX."""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
spec = importlib.util.spec_from_file_location(
    "sbx_status", Path(__file__).resolve().parents[1] / "bin" / "sbx-status.py"
)
sbx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbx)


class StatusTests(unittest.TestCase):
    def test_native_uses_resolved_host_executable(self):
        with patch.object(sbx, "executable", return_value="/trusted/sbx"), patch.object(
            sbx.subprocess, "run", return_value=sbx.subprocess.CompletedProcess([], 0, stdout="ok")
        ) as run:
            self.assertEqual(sbx.native("ls", "--json"), "ok")
        self.assertEqual(run.call_args.args[0], ["/trusted/sbx", "--no-input", "ls", "--json"])

    def test_ports_only_build_local_urls(self):
        values = [
            {"host_ip": "127.0.0.1", "host_port": 51000, "sandbox_port": 3000,
             "protocol": "tcp4", "secret": "not-output"},
            {"host_ip": "::1", "host_port": 51001, "sandbox_port": 3000, "protocol": "tcp6"},
            {"host_ip": "0.0.0.0", "host_port": 51002, "sandbox_port": 3000, "protocol": "tcp"},
        ]
        with patch.object(sbx, "structured", return_value=values):
            result = sbx.ports("sample")
        self.assertEqual(result[0]["local_http_url"], "http://127.0.0.1:51000")
        self.assertNotIn("secret", result[0])
        self.assertEqual(result[1]["local_http_url"], "http://[::1]:51001")
        self.assertFalse(result[2]["loopback"])
        self.assertNotIn("local_http_url", result[2])

    def test_port_rejects_host_spec_flags_and_git_transport(self):
        for value in ("0", "65536", "0.0.0.0:80:80", "--force", "9418"):
            with self.subTest(value=value), self.assertRaises(sbx.argparse.ArgumentTypeError):
                sbx.port(value)

    def test_volume_remove_refuses_unconfirmed_or_live_sandbox(self):
        with patch.object(sbx, "native") as native, patch.object(
            sbx, "inventory", return_value=[{"name": "sample"}]
        ):
            for confirm in ("different", "sample"):
                with self.assertRaises(sbx.Failure):
                    sbx.remove_volume("sample", "vol-1", confirm)
            native.assert_not_called()

    def test_volume_remove_refuses_foreign_volume(self):
        with patch.object(sbx, "inventory", return_value=[]), patch.object(
            sbx, "native", return_value="vol-2\n"
        ), patch.object(sbx, "structured") as structured:
            with self.assertRaises(sbx.Failure):
                sbx.remove_volume("sample", "vol-1", "sample")
            structured.assert_not_called()

    def test_volume_remove_only_exact_native_result(self):
        with patch.object(sbx, "inventory", return_value=[]), patch.object(
            sbx, "native", return_value="vol-1\n"
        ) as native, patch.object(sbx, "structured", return_value=[
            {"name": "vol-1", "action": "removed"}
        ]) as structured:
            result = sbx.remove_volume("sample", "vol-1", "sample")
        native.assert_called_once_with("volume", "ls", "--sandbox", "sample", "--quiet")
        structured.assert_called_once_with("volume", "rm", "vol-1", "--json")
        self.assertTrue(result["removed"])

    def test_volume_remove_refuses_reappearing_sandbox(self):
        with patch.object(sbx, "inventory", side_effect=[[], [{"name": "sample"}]]), patch.object(
            sbx, "native", return_value="vol-1\n"
        ), patch.object(sbx, "structured") as structured:
            with self.assertRaises(sbx.Failure):
                sbx.remove_volume("sample", "vol-1", "sample")
            structured.assert_not_called()

    def test_identity_reads_only_native_allowlisted_variables(self):
        with patch.object(sbx, "native", return_value="id-1\nsample\n/workspace\n1\n") as native:
            value = sbx.identity("sample")
        native.assert_called_once_with("exec", "--no-progress", "sample", "printenv",
                                       "SANDBOX_ID", "SANDBOX_NAME", "WORKSPACE_DIR", "IS_SANDBOX")
        self.assertEqual(value["SANDBOX_ID"], "id-1")
        with patch.object(sbx, "native", return_value="id-1\nother\n/workspace\n1\n"):
            with self.assertRaises(sbx.Failure):
                sbx.identity("sample")

    def test_doctor_does_not_emit_raw_diagnostics(self):
        with patch.object(sbx, "version", return_value={"client": "v0.57.0"}), patch.object(
            sbx, "native", side_effect=["false\n", "true\n", "none\n"]
        ), patch.object(sbx, "structured", return_value={"secret": "do-not-export"}):
            result = sbx.doctor()
        self.assertFalse(result["host_access_disabled"])
        self.assertTrue(result["https_only"])
        self.assertNotIn("do-not-export", str(result))

    def test_overview_combines_sanitized_inventory_and_disk_without_mutation(self):
        native_calls = []

        def native(*args):
            native_calls.append(args)
            if args == ("version", "--json"):
                return '{"client":{"version":"v0.57.0"},"server":{"version":"v0.57.0"}}'
            if args == ("ls", "--json"):
                return ('[{"name":"game","status":"running","agent":"codex","cpus":4,'
                        '"workspace":"/home/private/game","token":"secret-value"},'
                        '{"name":"web","state":"stopped","memory":8589934592}]')
            if args == ("df", "--format", "table"):
                return ('TYPE              TOTAL  ACTIVE  SIZE    RECLAIMABLE\n'
                        'Images            12     4       5.2GB   2GB (38%)\n'
                        'Containers        2      1       1.4GB   100MB (7%)\n'
                        'Local Volumes     3      2       unknown unknown\n'
                        'Kit Registry Cache -      -       3GiB    1GiB\n'
                        'Private details: secret-value\n')
            self.fail(f"Unexpected native command {args}")

        with patch.object(sbx, "native", side_effect=native):
            report = sbx.overview()
        self.assertEqual(native_calls, [("version", "--json"), ("ls", "--json"),
                                        ("df", "--format", "table")])
        self.assertEqual(report["sandboxes"][0]["name"], "game")
        self.assertEqual(report["sandboxes"][0]["cpus"], 4)
        self.assertEqual(report["sandboxes"][1]["state"], "stopped")
        self.assertEqual(report["disk"]["resources"]["images"]["size"], "5.2GB")
        self.assertEqual(report["disk"]["resources"]["volumes"]["size"], "unknown")
        self.assertEqual(report["disk"]["resources"]["kit_registry_cache"]["reclaimable"], "1GiB")
        self.assertTrue(report["declared_kits"])
        self.assertIn("unavailable", report["effective_kits"]["status"])
        self.assertNotIn("secret-value", str(report))
        self.assertNotIn("/home/private", str(report))

    def test_unknown_disk_schema_is_explicit_and_never_dumps_native_output(self):
        with patch.object(sbx, "native", return_value="Unexpected /private/path token=abcd\n"):
            report = sbx.disk_usage()
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["resources"], {})
        self.assertNotIn("/private/path", str(report))

    def test_prune_preview_requires_dry_run_and_does_not_export_mounts(self):
        calls = []

        def native(*args):
            calls.append(args)
            if args == ("prune", "--dry-run", "--format", "json"):
                return '[{"name":"web","workspace":"/private/repo","secret":"abc"}]'
            if args == ("template", "prune", "--dry-run", "--format", "json"):
                return '[{"id":"sha256:' + 'b' * 64 + '","secret":"abcd"}]'
            self.fail(f"Unexpected native command {args}")

        with patch.object(sbx, "native", side_effect=native):
            report = sbx.prune_preview()
        self.assertEqual(calls, [("prune", "--dry-run", "--format", "json"),
                                 ("template", "prune", "--dry-run", "--format", "json")])
        self.assertEqual(report["sandboxes"]["candidates"], [{"name": "web"}])
        self.assertEqual(report["templates"]["candidate_count"], 1)
        self.assertNotIn("/private/repo", str(report))
        self.assertNotIn("abcd", str(report))

    def test_overview_effective_kits_are_narrowly_reported_on_request(self):
        pin = "docker.io/sbx/codex@sha256:" + "a" * 64
        with patch.object(sbx, "structured", return_value={"kits": [
            {"reference": pin, "version": "0.177.3", "secret": "do-not-export"},
            {"source": "/private/local-kit", "version": "12.0"}
        ], "token": "do-not-export"}) as structured:
            report = sbx.effective_kits("game")
        structured.assert_called_once_with("inspect", "game", "--format", "json")
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["references"], [{"reference": pin, "version": "0.177.3"}])
        self.assertNotIn("do-not-export", str(report))
        self.assertNotIn("/private/local-kit", str(report))

    def test_overview_cli_entry_point(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import json
        with patch.object(sbx, "overview", return_value={"sandboxes": []}) as overview, patch.object(
            sbx.sys, "argv", ["sbx-status.py", "overview", "--kits", "--preview"]
        ), redirect_stdout(StringIO()) as stdout:
            self.assertEqual(sbx.main(), 0)
        overview.assert_called_once_with(include_kits=True, include_preview=True)
        self.assertEqual(json.loads(stdout.getvalue()), {"sandboxes": []})
