"""仅使用临时目录、文件远端和 Python 标准库。"""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import snapshots
import reports
import tasks
import validation
import workspace


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                         GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="local@example.invalid",
                         GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="local@example.invalid")
        env.start()
        self.addCleanup(env.stop)
        self.remote = self.root / "upstream"
        self.local = self.root / "demo"
        self.shared = self.root / "worktrees"
        for mod in (tasks, snapshots, workspace, reports):
            for key, val in (("SHARED", self.shared), ("ROOT", self.root), ("DOCS", self.root / "docs"), ("ARCHIVES", self.root / "archives")):
                if hasattr(mod, key):
                    change = patch.object(mod, key, val)
                    change.start()
                    self.addCleanup(change.stop)
        self.git(self.root, "init", "-b", "main", "upstream")
        self.commit(self.remote, "source", "old")
        self.git(self.root, "clone", "--quiet", "upstream", "demo")

    def git(self, path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], stderr=subprocess.PIPE).decode().strip()

    def commit(self, repo, name, data):
        (repo / name).write_text(data)
        self.git(repo, "add", name)
        self.git(repo, "commit", "-qm", name)

    def test_sync(self):
        self.commit(self.remote, "source", "new")
        (self.local / "AGENTS.md").write_text("local")
        tasks.sync_one(self.local, True)
        self.assertEqual((self.local / "source").read_text(), "old")
        tasks.sync_one(self.local, False)
        self.assertEqual((self.local / "source").read_text(), "new")
        self.assertEqual((self.local / "AGENTS.md").read_text(), "local")
        self.commit(self.remote, "AGENTS.md", "upstream")
        tasks.sync_one(self.local, False)
        self.assertNotEqual(self.git(self.local, "rev-parse", "HEAD"), self.git(self.remote, "rev-parse", "HEAD"))
        self.assertEqual((self.local / "AGENTS.md").read_text(), "local")

    def test_sync_protects_dirty_diverged_and_other_branch(self):
        self.commit(self.remote, "a", "change")
        self.commit(self.local, "b", "local")
        head = self.git(self.local, "rev-parse", "HEAD")
        tasks.sync_one(self.local, False)
        self.git(self.local, "switch", "-qc", "task")
        tasks.sync_one(self.local, False)
        self.git(self.local, "switch", "-q", "main")
        (self.local / "source").write_text("wip")
        tasks.sync_one(self.local, False)
        self.assertEqual(self.git(self.local, "rev-parse", "HEAD"), head)
        self.assertEqual((self.local / "source").read_text(), "wip")

    def test_task(self):
        p = self.shared / "dev_10001_demo/demo"
        p.parent.mkdir(parents=True)
        self.local.rename(p)
        self.git(p, "switch", "-qc", "dev_10001_demo")
        self.commit(p, "file.txt", "stage")
        self.git(p, "update-ref", "refs/remotes/origin/dev_10001_demo", self.git(p, "rev-parse", "HEAD"))
        row = next(workspace.inventory(p))
        with patch.object(tasks, "task_rows", return_value=[(p, row)]):
            tasks.task_command("10001", "delivery")
            (p / "source").write_text("change")
            with self.assertRaises(ValueError):
                tasks.task_command("10001", "delivery")
            (p / "test").write_text("untracked")
            self.assertIn("test", tasks.file_changes(p, tasks.BASE))
            for action in ("review", "resume", "diff"):
                tasks.task_command("10001", action)

    def test_private_snapshot(self):
        p = self.shared / "dev_10001_demo/demo"
        p.parent.mkdir(parents=True)
        self.local.rename(p)
        (p / "draft").write_bytes(b"\0unstaged")
        (p / "source").write_text("index")
        self.git(p, "add", "source")
        (p / "source").write_text("working")
        (p / ".gitignore").write_text("ignored\n")
        (p / "ignored").write_text("unrelated")
        row = next(workspace.inventory(p))
        before = self.git(p, "status", "--porcelain")
        with patch.object(snapshots, "task_rows", return_value=[(p, row)]):
            snapshots.archive("10001")
        dest = self.root / "new"
        snapshots.restore("10001", dest)
        restored = dest / p.relative_to(self.shared)
        self.assertEqual((restored / "draft").read_bytes(), b"\0unstaged")
        self.assertEqual((restored / "source").read_text(), "working")
        self.assertFalse((restored / "ignored").exists())
        self.assertTrue(list((dest / "_index").rglob("*.patch")))
        self.assertEqual(before, self.git(p, "status", "--porcelain"))
        with self.assertRaises(ValueError):
            snapshots.restore("10001", dest)

    def test_release_status_protects_dirty_and_public_branches(self):
        row = dict(next(workspace.inventory(self.local)), branch="dev_123_task")
        self.assertIn("HEAD 已入 main", workspace.report(self.local, row, "status"))
        self.assertIn("复核回收", workspace.report(self.local, row, "cleanup"))
        for branch in ("", "main", "qa_1.2.0", "dev_1.2.0", "master"):
            self.assertNotIn("复核回收", workspace.report(self.local, dict(row, branch=branch), "cleanup"))
        (self.local / "source").write_text("pending")
        self.assertNotIn("复核回收", workspace.report(self.local, row, "cleanup"))
        self.assertTrue(next(tasks.local_branches(self.local))[-1])

    def test_duplicate_rules_only(self):
        for r in (self.local, self.remote):
            (r / "AGENTS.md").write_text("same")
        def pending():
            return list(workspace.pending(self.remote, self.local, workspace.changes(self.local)))
        self.assertEqual(pending(), [])
        self.assertIn("重复指令 1", workspace.report(self.remote, next(workspace.inventory(self.local)), "status"))
        (self.local / "AGENTS.md").write_text("different")
        self.assertEqual(pending(), ["?? AGENTS.md"])
        (self.local / "AGENTS.md").write_text("same")
        self.git(self.local, "add", "AGENTS.md")
        self.assertEqual(pending(), ["A  AGENTS.md"])

    def test_multiple_bases(self):
        self.commit(self.local, "one", "1")
        one = self.git(self.local, "rev-parse", "HEAD")
        self.git(self.local, "switch", "-qc", "other", tasks.BASE)
        self.commit(self.local, "two", "2")
        two = self.git(self.local, "rev-parse", "HEAD")
        left = self.git(self.local, "commit-tree", "HEAD^{tree}", "-p", one, "-p", two, "-m", "left")
        right = self.git(self.local, "commit-tree", "HEAD^{tree}", "-p", two, "-p", one, "-m", "right")
        self.git(self.local, "update-ref", tasks.BASE, left)
        with self.assertRaisesRegex(ValueError, "多个共同祖先"):
            tasks.merge_base(self.local, right)

    def test_reports_are_read_only(self):
        p = self.shared / "dev_10001_task/demo"
        p.parent.mkdir(parents=True)
        repo = self.root / "owner"
        repo.mkdir()
        self.git(self.root, "clone", "--separate-git-dir", str(repo / ".git"), str(self.remote), str(p))
        row = {"path": p, "branch": "dev_10001_task", "HEAD": self.git(p, "rev-parse", "HEAD")}
        self.assertEqual(reports.inspect(repo, row)[0], "已合入待复核")
        (p / "source").write_text("wip")
        before = self.git(p, "status", "--porcelain")
        with patch.object(reports, "repositories", return_value=[repo]), patch.object(reports, "inventory", return_value=[row]), \
             patch.object(reports, "task_rows", return_value=[(repo, row)]), patch.object(reports, "projects", return_value=[repo]), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            for mode in ("dashboard", "cleanup", "finish"):
                reports.report(mode, "10001" if mode == "finish" else None)
        self.assertEqual(out.getvalue().count("[保护改动]"), 3)
        self.assertIn("同组文件快照", out.getvalue())
        self.assertEqual(before, self.git(p, "status", "--porcelain"))

    def test_archive_refuses_escape(self):
        base = snapshots.ARCHIVES
        base.mkdir()
        with zipfile.ZipFile(base / "danger--1.zip", "w") as z:
            z.writestr("../../escape", b"x")
        with self.assertRaises(ValueError):
            snapshots.restore("danger", self.root / "restore")
        self.assertFalse((self.root / "escape").exists())
        old = base / "old"
        old.mkdir()
        with tarfile.open(old / "code--worktrees--dev_10002_test--repo.tar.gz", "w:gz") as t:
            t.add(self.local / "source", arcname="code/worktrees/dev_10002_test/repo/source")
        snapshots.restore("10002", self.root / "legacy")
        self.assertTrue((self.root / "legacy/code/worktrees/dev_10002_test/repo/source").exists())

    def test_public_and_rules(self):
        self.assertEqual(workspace.public_branch({"qa_1.2.3", "qa_1.11.0"}, "qa", None), "qa_1.11.0")
        with self.assertRaises(ValueError):
            workspace.public_branch({"dev_1.2.3","dev_1.4.0"}, "dev", None)
        (self.remote / "module").mkdir()
        (self.remote / "module/AGENTS.md").write_text("nested")
        (self.remote / "CLAUDE.md").write_text("shared")
        (self.local / "CLAUDE.md").write_text("keep")
        workspace.copy_rules(self.remote, self.local)
        self.assertEqual((self.local / "CLAUDE.md").read_text(), "keep")
        self.assertEqual((self.local / "module/AGENTS.md").read_text(), "nested")

    def test_java_and_frontend(self):
        p = self.local
        (p / "pom.xml").write_text("<project><properties><java.version>1.8</java.version></properties></project>")
        (p / "core/src/test/java").mkdir(parents=True)
        (p / "core/pom.xml").write_text("<project/>")
        (p / "core/src/test/java/FooTest.java").touch()
        version, cmd = validation.plan(p, ["core/src/main/java/Foo.java",".openidea/.gitignore"])
        self.assertEqual(version, "8")
        self.assertIn("-Dtest=FooTest", cmd)
        (p / "mise.toml").write_text('java = "17"')
        (p / "mise.local.toml").write_text('java = "21"')
        self.assertEqual(validation.jdk(p), "21")
        (p / "pom.xml").unlink()
        (p / "pnpm-lock.yaml").touch()
        (p / "package.json").write_text('{"scripts":{"test":"vitest run"}}')
        (p / "example.test.ts").touch()
        self.assertEqual(validation.plan(p, ["example.test.ts"])[1][-1], "example.test.ts")

    def test_readme(self):
        d = self.root / "docs/10001-sample"
        d.mkdir(parents=True)
        (d / "README.md").write_text("# sample\n## 当前进度\n下一步 做回归\n### 旧记录\n历史数据\n")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            tasks.progress("dev_10001_sample")
        self.assertIn("做回归", output.getvalue())
        self.assertNotIn("历史数据", output.getvalue())

    def test_summary_links_documents(self):
        import requirements
        docs = self.root / "docs/10001-demo"
        docs.mkdir(parents=True)
        (docs / "README.md").write_text(
            "# 示例\n## 验收条件\n- **A01 下单**：成功\n| A02 | 发货 | 完成 |\n- A03 退款\n"
            "~~~\n- A77 伪造\n~~~\n## 当前进度\n下一步复核\n### 原方案记录\n- A78 历史\n")
        (docs / "方案.md").write_text(
            "### T01.1 建单\n- 对应验收：A01–A02\n- 仓库与改动范围：demo\n"
            "### Phase 2：回归\n- 验收映射：A02、A09\n"
            "| 编号 | 开发任务 | 前置依赖 | 验收项 |\n| M4.10 | 发货 | M4.1 | A02 |\n"
            "| 编号 | 仓库 | 任务内容 |\n| T1-01 | demo | 迁移 |\n")
        (docs / "实施与验收.md").write_text(
            "## 2026-12-10\n### 执行范围\n- 任务及验收编号：T01.1 / A01\n### 验证证据\n"
            "- 结论：未通过\n### 发布记录\n- Task ID 与提交结果：123 已提交\n"
            "## 复验\n- 任务及验收编号：A02\n- 结论：未验证\n"
            "### 2026-12-12 · T1-01 本地验证\n- 定向单测 23 项通过\n")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            requirements.summary("10001", [])
        text = output.getvalue()
        for token in ("10001", "T01.1", "Phase 2", "M4.10", "T1-01", "A01、A02", "未通过",
                      "未验证", "23 项通过", "未关联任务 A03", "未定义验收 A09", "未登记工作区", "已提交"):
            self.assertIn(token, text)
        for token in ("A77", "A78", "部署成功"):
            self.assertNotIn(token, text)

    def test_verify_summary_is_bound_to_checkout(self):
        import requirements
        row = next(workspace.inventory(self.local))
        rows = [(self.local, row)]
        def summary():
            with contextlib.redirect_stdout(io.StringIO()) as out:
                requirements.summary("10001", rows)
            return out.getvalue()
        with patch.object(validation, "task_rows", return_value=rows):
            validation.run_check("10001", "demo", False)
            self.assertIn("无执行记录", summary())
            validation.run_check("10001", "demo", True)
            self.assertIn("差异检查成功", summary())
            (self.local / "note.md").write_text("first")
            self.assertIn("需重验", summary())
            validation.run_check("10001", "demo", True)
            self.assertIn("差异检查成功", summary())
            (self.local / "note.md").write_text("other")
            self.assertIn("需重验", summary())
            (self.local / "source").write_text("trailing   \n")
            with patch.object(validation, "recommend", return_value=(None, ["git", "diff", "--check", "HEAD"])):
                with self.assertRaises(subprocess.CalledProcessError):
                    validation.run_check("10001", "demo", True)
            self.assertIn("差异检查失败", summary())
            self.assertNotIn("差异检查成功", summary())

    def test_writer_and_qa_exception(self):
        with workspace.writer(self.local):
            with self.assertRaises(ValueError):
                with workspace.writer(self.local):
                    self.fail("duplicate writer")
        with workspace.writer(self.local):
            pass
        with patch.object(workspace, "exclusive_directory") as lock:
            with workspace.writer(self.shared / "integration-qa/demo"):
                lock.assert_not_called()

    def test_moved_script(self):
        bin_dir = self.local / "node_modules/.bin"
        bin_dir.mkdir(parents=True)
        script = bin_dir / "tsc"
        script.write_text('export NODE_PATH="/old/worktrees/foo/node_modules"')
        self.assertEqual(workspace.moved_scripts(self.local), 1)
        script.write_text(f'export NODE_PATH="{self.local}/node_modules/.pnpm"')
        self.assertEqual(workspace.moved_scripts(self.local), 0)
