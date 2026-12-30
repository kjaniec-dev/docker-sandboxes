"""Verify the checksum-locked CLI installation before packaging a kit."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "mixins/dev/install-cli.py"
spec = importlib.util.spec_from_file_location("install_cli", MODULE)
installer = importlib.util.module_from_spec(spec)


class CliInstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_sbx_mixin_final_stage_exports_from_scratch(self):
        # The V3 kit frontend emits a diff relative to the final FROM, unlike
        # a plain Dockerfile build. A final FROM payload silently exports none
        # of the inherited files or configuration.
        recipe = (MODULE.parent / "dev.dockerfile").read_text()
        stages = recipe.splitlines()
        final = max(i for i, line in enumerate(stages) if line.startswith("FROM "))
        self.assertEqual(stages[final], "FROM scratch AS kit")
        self.assertIn("COPY --from=tools /opt/sbx-dev /opt/sbx-dev", stages[final:])
        self.assertIn("COPY configure-agent.py /opt/sbx-dev/configure-agent.py", stages[final:])

    def test_exact_pins_for_both_platforms(self):
        pins = json.loads((MODULE.parent / "cli-pins.json").read_text())
        self.assertEqual(pins["git"]["version"], "2.98.0")
        self.assertEqual(set(pins["tools"]), {
            "git-lfs", "gh", "jq", "fd", "fzf", "shellcheck", "shfmt", "just"
        })
        for tool in pins["tools"].values():
            self.assertEqual(set(tool["platforms"]), {"amd64", "arm64"})
            for artifact in tool["platforms"].values():
                self.assertRegex(artifact["sha256"], r"^[a-f0-9]{64}$")
                self.assertTrue(artifact["url"].startswith("https://github.com/"))

    def test_verified_binary_is_executable_and_only_expected_member_is_written(self):
        spec.loader.exec_module(installer)
        archive = self.root / "tool.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name in ("tool/bin/tool", "../unwanted"):
                payload = b"\x7fELFfixture"
                info = tarfile.TarInfo(name)
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
        dest = self.root / "libexec/tool"
        dest.parent.mkdir()
        installer.install_binary(archive, hashlib.sha256(archive.read_bytes()).hexdigest(),
                                 "tool/bin/tool", dest)
        self.assertEqual(dest.read_bytes(), b"\x7fELFfixture")
        self.assertTrue(dest.stat().st_mode & 0o111)
        self.assertFalse((self.root / "unwanted").exists())

    def test_rejects_bad_checksum_and_non_regular_or_missing_member(self):
        spec.loader.exec_module(installer)
        archive = self.root / "tool.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            link = tarfile.TarInfo("tool/bin/tool")
            link.type = tarfile.SYMTYPE
            link.linkname = "/bin/sh"
            tar.addfile(link)
        dest = self.root / "tool"
        with self.assertRaisesRegex(ValueError, "checksum"):
            installer.install_binary(archive, "0" * 64, None, dest)
        sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        for member in ("tool/bin/tool", "missing"):
            with self.subTest(member=member), self.assertRaisesRegex(ValueError, "regular member"):
                installer.install_binary(archive, sha, member, dest)
        self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
