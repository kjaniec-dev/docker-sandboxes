"""Offline command contract tests. These do not launch SBX."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "sbx_status", Path(__file__).resolve().parents[1] / "bin" / "sbx-status.py"
)
sbx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbx)


class StatusTests(unittest.TestCase):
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
        with patch.object(sbx, "version", return_value={"client": "v0.56.0"}), patch.object(
            sbx, "native", side_effect=["false\n", "true\n", "none\n"]
        ), patch.object(sbx, "structured", return_value={"secret": "do-not-export"}):
            result = sbx.doctor()
        self.assertFalse(result["host_access_disabled"])
        self.assertTrue(result["https_only"])
        self.assertNotIn("do-not-export", str(result))
