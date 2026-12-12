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

    def test_custom_git_workspace(self):
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="Demo", GIT_COMMITTER_NAME="Demo",
                        GIT_AUTHOR_EMAIL="example@example.invalid", GIT_COMMITTER_EMAIL="example@example.invalid",
                        GIT_ALLOW_PROTOCOL="file")
        cfg = self.home / "options.toml"
        cfg.write_text("""[workspace]
root = "~/demo"
worktrees = "tasks"
docs = "notes"
repositories = ["api"]
[git]
base_branch = "release"
remote = "upstream"
feature_pattern = "feat-{id}-{slug}"
[integration]
qa_directory = "acceptance"
qa_prefix = "test"
[agents]
enabled = []
""")
        self.call("install.sh", "--config", cfg)
        code = self.home / "demo"
        remote = self.home / "remote"
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=code, env=self.env, text=True, stderr=subprocess.PIPE).strip()
        git("init", "-qb", "release", remote)
        git("-C", remote, "commit", "-qm", "base", "--allow-empty")
        git("-C", remote, "branch", "test_2.0.0")
        git("clone", "-qo", "upstream", remote, "api")
        git("init", "-q", "hidden")
        self.call(self.cli, "create", "42", "sample", "hidden", success=False)
        self.call(self.cli, "create", "42", "sample", "api")
        p = code / "tasks/feat-42-sample/api"
        self.assertEqual(git("-C", p, "branch", "--show-current"), "feat-42-sample")
        self.assertIn("已入 release", self.call(self.cli, "status", "42"))
        docs = code / "notes/42-demo"
        docs.mkdir()
        (docs / "README.md").write_text("## 当前进度\n等待核对")
        self.assertIn("等待核对", self.call(self.cli, "resume", "42"))
        self.call(self.cli, "qa", "api", "--create")
        self.assertEqual(git("-C", "tasks/acceptance/api", "branch", "--show-current"), "test_2.0.0")
        self.call(self.cli, "sync", "--check")
        self.call(self.cli, "create", "43", "retry", "api", "--hotfix")
        self.assertIn("hotfix_43_retry", self.call(self.cli, "cleanup", "--plan"))
        self.assertFalse((self.home / ".codex").exists())

    def test_interactive_selection(self):
        subprocess.run([self.tools / "install.sh", "--choose"], cwd=self.home, env=self.env,
                       input="none\nn\nn\nn\nn\n", text=True, check=True, capture_output=True)
        self.assertFalse((self.home / "code/AGENTS.md").exists())
        self.assertFalse((self.home / "code/docs/templates").exists())
        self.call("install.sh", "--check")
        self.assertNotIn("javac", self.call(self.cli, "doctor"))

    def test_skills_cli_and_personal_restore(self):
        (self.home / "profile.toml").write_text('[agents]\nenabled=["codex"]\n')
        choice = self.home / "skills.toml"
        choice.write_text('[packages]\nbuiltin=["workflow-test-first"]\n')
        self.call("install.sh", "--profile", self.home)
        self.call("install.sh", "--check")
        def skills(*args, **opts):
            return self.call(self.cli, "skills", *args, **opts)
        self.assertIn("workflow-test-first", skills("recommend", "--profile", "personal"))
        self.assertIn("108", skills("recommend"))
        for role in ("minimal", "java", "frontend", "architect", "full"):
            self.assertIn("只读预览", skills("install", "--profile", role, "--dry-run"))
        self.assertFalse((self.home / ".local/share/ai-dev-workflow/skill-packs").exists())
        skills("restore")
        entry = self.home / ".agents/skills/workflow-test-first"
        self.assertTrue(entry.is_symlink())
        self.assertIn("workflow-test-first", skills("list"))
        self.assertIn("锁定版本一致", skills("outdated"))
        self.assertIn("无需更新", skills("update", "builtin"))
        skills("doctor")
        saved = self.home / "export.toml"
        skills("export", "--to", saved)
        skills("export", "--to", saved, success=False)
        self.assertNotIn(str(self.home), saved.read_text())
        entry.unlink()
        skills("doctor", success=False)
        skills("restore", "--from", saved)
        skills("doctor")
        self.assertTrue(entry.is_symlink())
        self.assertFalse((self.home / ".gemini").exists())
        self.call("install.sh", "--check")

    def test_skills_protect_native_plugin_and_reject_invalid_profile(self):
        self.call("install.sh")
        path = self.home / ".codex/config.toml"
        path.write_text('[plugins."agent-skills@agent-skills"]\nenabled=true\n')
        self.assertIn("原生", self.call(self.cli, "skills", "install", "agent-skills", "--dry-run", success=False))
        self.assertIn("code-review-and-quality", self.call(self.cli, "skills", "export", "--discover"))
        choice = self.home / "bad.toml"
        for config in ('[packages]\npstack=["../escape"]', '[packages]\nbuiltin=["*"]\n[commits]\nbuiltin="bad"',
                       '[packages]\npony=["*"]', '[packages]\npstack=["tdd"]\n[overrides]\npstack="absent"'):
            choice.write_text(config)
            self.call(self.cli, "skills", "restore", "--from", choice, success=False)
        self.assertFalse((self.home / ".local/share/ai-dev-workflow/skill-packs").exists())
