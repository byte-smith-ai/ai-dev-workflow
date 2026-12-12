"""本地合成技能和临时宿主，不联网、不读取本机插件内容。"""
from pathlib import Path
import os
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import skill_sources as sources
import skill_store as store


class Skills(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / "upstream"
        self.repo.mkdir()
        (self.repo / "LICENSE").write_text("MIT License")
        self.spec = dict(url="https://github.com/example/demo.git", repository="example/demo", version="1", commit="a"*40,
                         names={"one": "demo-one", "two": "demo-two"})
        for name in self.spec["names"]:
            folder = self.repo / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: /one\n---\n[see](../two/SKILL.md)")
        for mock in [patch.object(store, "HOME", self.home), patch.object(store, "STORE", self.home / "store"),
                     patch.object(store, "catalog", return_value={"demo": self.spec}),
                     patch.object(sources, "fetch", self.fetch)]:
            mock.start()
            self.addCleanup(mock.stop)

    def fetch(self, folder, spec):
        path = folder / "test.tar"
        with tarfile.open(path, "w") as arc:
            for child in self.repo.iterdir():
                arc.add(child, arcname=child.name)
        return path

    def test_install_and_upgrade(self):
        store.install({"demo": ["one"]}, dry_run=True)
        self.assertFalse(store.STORE.exists())
        store.install({"demo": ["one"]})
        one = self.home / ".agents/skills/demo-one"
        self.assertEqual(one.resolve(), (self.home / ".gemini/config/skills/demo-one").resolve())
        self.assertIn("name: demo-one", (one / "SKILL.md").read_text())
        self.assertIn("../demo-two/", (one / "SKILL.md").read_text())
        before = one.resolve()
        store.install({"demo": ["one", "two"]})
        self.assertEqual(one.resolve(), before)
        self.spec["commit"] = "b"*40
        with self.assertRaises(ValueError):
            store.install({"demo": ["one"]})
        store.install({"demo": ["one"]}, update=True)
        self.assertNotEqual(one.resolve(), before)
        self.assertTrue(before.exists())
        (one / "SKILL.md").write_text("user change")
        with self.assertRaisesRegex(ValueError, "本地修改"):
            store.install({"demo": ["one"]}, update=True)

    def test_protect_existing(self):
        other = self.home / ".codex/skills/demo-two"
        other.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "同名"):
            store.install({"demo": ["one", "two"]})
        self.assertFalse(store.STORE.exists())

    def test_unsafe_archive(self):
        for path in ["skills/../escape", "skills/.Git/config", "skills/one/link"]:
            arc = self.home / "bad.tar"
            with tarfile.open(arc, "w") as out:
                item = tarfile.TarInfo(path)
                if path.endswith("link"):
                    item.type = tarfile.SYMTYPE
                    item.linkname = "/tmp"
                out.addfile(item)
            with self.assertRaisesRegex(ValueError, "路径|普通文件"):
                sources.extract(arc, self.home / "dest")

    def test_activation_rollback(self):
        original = Path.symlink_to
        def link(p, *args, **kwargs):
            if ".gemini" in p.parts:
                raise OSError("模拟写入中断")
            return original(p, *args, **kwargs)
        with patch.object(Path, "symlink_to", link), self.assertRaises(OSError):
            store.install({"demo": ["one"]})
        self.assertFalse(os.path.lexists(self.home / ".agents/skills/demo-one"))
        self.assertEqual(store.state(), {})

    def test_builtin_offline(self):
        spec = sources.catalog()["builtin"]
        with patch.object(store, "catalog", return_value={"builtin": spec}), patch.object(sources, "fetch") as fetch:
            store.install({"builtin": ["workflow-test-first", "workflow-architecture"]})
            self.assertEqual(len(store.links(store.state())), 4)
            fetch.assert_not_called()

    def test_overlay_requires_exact_text_and_pinned_commit(self):
        import hashlib
        import json
        target = "skills/demo-one/SKILL.md"
        text = "---\nname: demo-one\ndescription: /demo-one\n---\n[see](../demo-two/SKILL.md)"
        delta = {"before": hashlib.sha256(text.encode()).hexdigest(), "edits": [[2, 3, "description: 定制说明\n"]]}
        path = self.home / "demo.json"
        for name, rev in [(target, "b"*40), ("skills/demo-one/../../outside.md", "a"*40),
                          ("skills/demo-one/run.sh", "a"*40), ("skills/demo-one/missing.md", "a"*40)]:
            path.write_text(json.dumps(dict(commit=rev, files={name: delta})))
            with self.assertRaises(ValueError):
                store.install({"demo": ["one"]}, overrides={"demo": path})
        path.write_text(json.dumps(dict(commit="a"*40, files={target: delta})))
        store.install({"demo": ["one"]}, overrides={"demo": path})
        self.assertIn("定制说明", (self.home / ".agents" / target).read_text())
        with self.assertRaisesRegex(ValueError, "个人差异"):
            store.install({"demo": ["one"]}, update=True)

    def test_preserve_upstream_readme_and_external_links(self):
        url = "https://github.com/example/demo/tree/main/skills/one"
        (self.repo / "README.md").write_text(f"[url]({url}) [local](./skills/one/SKILL.md)")
        store.install({"demo": ["one"]})
        folder = (self.home / ".agents/skills/demo-one").resolve().parents[1]
        readme = (folder / "README.md").read_text()
        self.assertIn(url, readme)
        self.assertIn("./skills/demo-one/SKILL.md", readme)
