"""全程离线，在两个临时 HOME 间演示技能选择、导出和换机恢复。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parents[1]


def demo(base):
    manifest = base / "selection.toml"
    for name in ("first", "second"):
        home = base / name
        home.mkdir()
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "WT_PYTHON": sys.executable}
        wt = home / ".local/bin/wt"
        subprocess.run([SOURCE / "install.sh"], cwd=home, env=env, check=True, stdout=subprocess.DEVNULL)

        def run(*args):
            subprocess.run([wt, "skills", *args], cwd=home, env=env, check=True)

        if name == "first":
            run("install", "--profile", "minimal", "--dry-run")
            assert not (home / ".local/share/ai-dev-workflow/skill-packs").exists()
            run("install", "--profile", "minimal")
            run("export", "--to", manifest)
        else:
            run("restore", "--from", manifest)
            run("restore", "--from", manifest)
        run("doctor")
        entries = [home / d / "workflow-test-first" for d in (".agents/skills", ".gemini/config/skills")]
        assert all(e.is_symlink() and (e / "SKILL.md").is_file() for e in entries)
        assert entries[0].resolve() == entries[1].resolve()
        assert entries[0].resolve().is_relative_to(home)
    print("离线换机演示通过，两个宿主共享同一份本机技能。")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        demo(Path(tmp).resolve())
