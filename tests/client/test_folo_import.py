import hashlib
import json
import re
import subprocess
import unittest
from pathlib import Path

CLIENT = Path(__file__).resolve().parents[2] / "client"


class FoloImport(unittest.TestCase):
    def test_tracked_files_exclude_local_settings_and_restricted_icons(self):
        files = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "."], cwd=CLIENT
        ).decode().split("\0")
        for file in files:
            self.assertFalse(file.endswith((".pem", ".pfx", ".env")), file)
            self.assertFalse(file.startswith(("icons/mgc/", "apps/mobile/src/icons/")), file)

    def test_releasable_icon_coverage(self):
        aliases = json.loads((CLIENT / "packages/configs/tailwindcss/reader-icons.json").read_text())
        sources = subprocess.check_output(
            ["git", "grep", "-h", "i-mgc-", "--", "apps", "packages"], cwd=CLIENT
        ).decode()
        required = set(re.findall(r"i-mgc-([a-z0-9-]+)", sources))
        self.assertTrue(required)
        self.assertFalse(required - aliases.keys())
        self.assertEqual(aliases["search-cute-re"], "search-line")
        self.assertEqual(aliases["star-cute-fi"], "star-fill")
        for file in ("../scripts/windows/build-folo.ps1", "../scripts/macos/build.sh",
                     "packages/configs/tailwindcss/web.ts"):
            source = (CLIENT / file).read_text(encoding="utf-8")
            self.assertNotIn("restore_icons", source)
            self.assertNotIn("icons/mgc", source)

    def test_find_bar_uses_independent_artwork(self):
        # Only fingerprints of the three excluded upstream paths are kept.
        restricted = {
            "8b2bdc26842f60a27cae0f42e154dfd1cc81b742d2d66d37eabf395fe3d79761",
            "b5effd77b887ff2f8d1f0942523bcf2ecc61704bfa673c815986c56ee3052d8e",
            "f894a50baa032013277fbf74b9657c8f73842ded94b3021873d1151ee05a168e",
        }
        source = (CLIENT / "apps/desktop/layer/main/src/manager/find-bar-page.ts").read_text(encoding="utf-8")
        paths = re.findall(r'"(M[^"]+)"', source)
        self.assertFalse(restricted.intersection(hashlib.sha256(s.encode()).hexdigest() for s in paths))

    def test_local_build_has_no_upstream_release_commands(self):
        desktop = CLIENT / "apps/desktop"
        scripts = json.loads((desktop / "package.json").read_text(encoding="utf-8"))["scripts"]
        self.assertFalse({"bump", "hotfix", "publish", "apply:release-config"} & scripts.keys())
        self.assertFalse((desktop / "forge.config.cts").exists())
        self.assertTrue(json.loads((CLIENT / "packages/readability/package.json").read_text(encoding="utf-8"))["private"])

    def test_original_workspace(self):
        package = json.loads((CLIENT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["license"], "AGPL-3.0-only")
        self.assertEqual(package["author"], "Folo Team")
        self.assertTrue((CLIENT / "apps/desktop/layer/renderer/src/lib/api-client.ts").is_file())
        self.assertTrue((CLIENT / "packages/internal/store/src/context.ts").is_file())
        self.assertFalse((CLIENT / ".git").exists())
        for filename, digest in {
            "LICENSE": "d4d9a9105552e3db12fa1ac3c9304757da4e7da48277a8eab7d226601a685886",
            "pnpm-lock.yaml": "e6ea5d34517661f3cad22b4af5aaeb86f0a9cd090b8be7d92435f75b4118249a",
            "pnpm-workspace.yaml": "3055abf3980f44ec53f46275630e201fc2aefbc7bcc1f9209eed09f371d77dec",
        }.items():
            with self.subTest(filename=filename):
                self.assertEqual(hashlib.sha256((CLIENT / filename).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
