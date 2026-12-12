"""使用一次性 HOME 和原生安装入口，禁止读取真实个人配置。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.tools = self.home / "arbitrary path"
        shutil.copytree(Path(__file__).resolve().parents[1], self.tools,
                        ignore=shutil.ignore_patterns(".git", "__pycache__"))
        self.env = dict(HOME=str(self.home), PATH=os.environ["PATH"], WT_PYTHON=sys.executable)
        self.cli = self.home / ".local/bin/wt"

    def call(self, name, *args, success=True):
        proc = subprocess.run([self.tools / name, *args], cwd=self.home, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode == 0, success, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def test_lifecycle(self):
        self.call("install.sh", "--dry-run")
        self.assertFalse(self.cli.exists())
        self.call("install.sh")
        self.call("install.sh")
        self.call("install.sh", "--check")
        self.assertEqual(self.call(self.cli, "list"), "")
        source = self.tools / "agents/shared/AGENTS.md"
        target = self.home / "code/AGENTS.md"
        old = target.read_text()
        source.write_text("new")
        self.call("install.sh", "--check", success=False)
        self.call("update.sh")
        self.assertIn("new", target.read_text())
        self.call("install.sh", "--rollback")
        self.assertEqual(target.read_text(), old)
        target.write_text("manual")
        self.call("uninstall.sh", success=False)
        self.assertEqual(target.read_text(), "manual")
        self.assertTrue(self.cli.exists())
        target.write_text(old)
        self.call("uninstall.sh")
        self.assertFalse(self.cli.exists())
        self.assertTrue((self.home / "code/worktrees").is_dir())
        self.call("install.sh", "--rollback")
        self.assertEqual(target.read_text(), old)

    def test_existing_file_aborts_everything(self):
        file = self.home / ".codex/AGENTS.md"
        file.parent.mkdir()
        file.write_text("existing")
        self.call("install.sh", success=False)
        self.assertFalse(self.cli.exists())
        self.assertFalse((self.home / "code").exists())
        self.assertEqual(file.read_text(), "existing")

    def test_profile(self):
        (self.home / "profile.toml").write_text('[workspace]\nroot="~/dev"\n[agents]\nenabled=["codex"]\n')
        (self.home / "preferences.md").write_text("personal")
        cfg = self.home / "extra.toml"
        cfg.write_text('[workspace]\nroot="~/projects"\n[modules]\ntemplates=false\n')
        self.call("install.sh", "--profile", self.home, "--config", cfg)
        self.call("install.sh", "--check")
        self.assertFalse((self.home / ".gemini").exists())
        self.assertIn("personal", (self.home / "projects/AGENTS.md").read_text())
        self.assertFalse((self.home / "projects/docs/templates").exists())
        self.assertTrue((self.home / "projects/worktrees/integration-dev").is_dir())
        self.assertEqual(self.call(self.cli, "list"), "")
        cfg.write_text('[workspace]\nunknown=true')
        self.call("update.sh", success=False)
        self.assertEqual(self.call(self.cli, "list"), "")
