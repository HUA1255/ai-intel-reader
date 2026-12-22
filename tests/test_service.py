"""Windows 服务 CLI 仅演练，不调用安装、停止或系统配置命令。"""

import json
import os
import secrets
import tempfile
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "需要 Windows")
class ServiceCli(unittest.TestCase):
    def launcher(self, filename, *args):
        with tempfile.TemporaryDirectory(prefix="reader launcher ") as tmp:
            result = subprocess.run(
                ["cmd.exe", "/d", "/c", ROOT / filename, *args],
                cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
            )
            self.assertFalse(list(Path(tmp).iterdir()))
            return result

    def test_sample_without_native_tools_explains_first_run(self):
        result = self.launcher("Start-Reader.cmd", "--bin-dir", ".")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"prepare_native.py", result.stderr)
        suite = self.launcher("Test-Reader.cmd", "--all", "--bin-dir", ".")
        self.assertEqual(suite.returncode, 2)
        self.assertIn("验收失败".encode(), suite.stderr)
        self.assertNotIn(b"--layout", suite.stdout)

    def test_automated_launcher_rejects_personal_mode_and_reports_failure(self):
        result = self.launcher("Test-Reader.cmd", "--dev", "--invalid")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"--dev: not allowed with argument --test", result.stderr)
        self.assertIn(b"Reader failed", result.stdout)

    def test_start_launcher_resolves_project_from_another_directory(self):
        result = self.launcher("Start-Reader.cmd", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"--import-feeds", result.stdout)

    def test_full_suite_requires_explicit_opt_in_to_online_sources(self):
        result = self.launcher("Start-Reader.cmd", "--test", "--all", "--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"native_search.py --client", result.stdout)
        self.assertIn(b"native_dashboard.py", result.stdout)
        self.assertNotIn(b"--online", result.stdout)
        self.assertNotIn(b"native_recovery.py", result.stdout)
        online = self.launcher("Start-Reader.cmd", "--test", "--all", "--list", "--online")
        self.assertEqual(online.returncode, 0, online.stderr)
        self.assertIn(b"native_recovery.py --online", online.stdout)
        self.assertIn(b"native_device.py --online", online.stdout)

    def plan(self, action):
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", "scripts/windows/service.py", action],
            cwd=ROOT, encoding="utf-8", capture_output=True, check=True,
        )
        plan = json.loads(completed.stdout)
        self.assertFalse(plan["apply"])
        return plan

    def test_shared_reader_and_readonly_token_rejected_before_boot(self):
        token = secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "reader"
            result = subprocess.run(
                [sys.executable, "-X", "utf8", "scripts/windows/start-reader.py", "--dev",
                 "--home", home, "--bin-dir", tmp, "--ports", "35415", "38015", "38115"],
                env=os.environ | {"AI_READER_TOKEN": token, "AI_READER_READONLY_TOKEN": token},
                cwd=ROOT, encoding="utf-8", capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(token, result.stderr + result.stdout)
            self.assertFalse(home.exists())

    def test_install_and_reinstall_manage_one_service(self):
        plan = self.plan("install")
        self.assertEqual(plan, self.plan("install"))
        self.assertEqual(plan["service"], "AIIntelCollector")
        self.assertEqual(plan["account"], r"NT SERVICE\AIIntelCollector")
        self.assertEqual(plan["start"], "delayed-auto")
        self.assertTrue(Path(plan["home"]).is_absolute())
        self.assertNotIn(plan["home"], plan["command"])
        self.assertIn("service.py", plan["command"])
        self.assertIn("restart/", plan["recovery"])
        self.assertNotIn("password", str(plan).lower())

    def test_uninstall_keeps_data(self):
        self.assertEqual(self.plan("uninstall")["steps"], ["stop", "delete-service"])
        for action in ("start", "stop"):
            self.assertEqual(self.plan(action)["steps"], [action])

    def test_maintenance_is_dry_run_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "instance"
            for action, options in (
                ("backup", []), ("verify", []), ("restore", ["--to", Path(tmp) / "restored"]),
                ("upgrade", ["--release", Path(tmp) / "v2"]), ("rollback", []),
            ):
                command = [sys.executable, "-X", "utf8", "scripts/windows/maintenance.py",
                           action, "before-v2", "--home", home, *options]
                result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
                plan = json.loads(result.stdout)
                self.assertEqual(plan["action"], action)
                self.assertFalse(plan["apply"])
                self.assertFalse(home.exists())


if __name__ == "__main__":
    unittest.main()
