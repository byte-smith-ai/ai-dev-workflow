"""离线运行两个仓库从接入、验证到归档恢复的全过程。"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]


def demo(home):
    root = home / "code"
    wt = home / ".local/bin/wt"
    env = dict(HOME=str(home), PATH=os.environ["PATH"], WT_PYTHON=sys.executable,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Sample", GIT_AUTHOR_EMAIL="demo@example.invalid",
               GIT_COMMITTER_NAME="Sample", GIT_COMMITTER_EMAIL="demo@example.invalid")

    def run(*cmd, cwd=home, verbose=False, reject=False):
        result = subprocess.run(cmd, env=env, cwd=cwd, text=True, capture_output=True)
        if (result.returncode == 0) == reject:
            raise RuntimeError(f"{cmd}\n{result.stdout}\n{result.stderr}")
        if verbose:
            print(result.stdout.strip())
        return result.stdout.strip()

    run(SOURCE / "install.sh")
    run(SOURCE / "install.sh", "--check")
    shutil.copytree(HERE / "10001-退款原因", root / "docs/10001-退款原因")
    for name in ("api", "web"):
        remote = home / f"remote-{name}"
        run("git", "init", "-q", "-b", "main", remote)
        run("git", "commit", "-qm", "base", "--allow-empty", cwd=remote)
        run("git", "branch", "qa_1.0.0", cwd=remote)
        run("git", "clone", "-q", remote, root / name)
    run(wt, "create", "10001", "refund", "api", "web")
    run(wt, "create", "10001", "refund", "api", "web")
    group = Path(run(wt, "open", "10001"))
    assert group == root / "worktrees/dev_10001_refund"
    for name in ("api", "web"):
        (group / name / "example.md").write_text(f"# {name} change\n")
    assert "A03" in run(wt, "summary", "10001", verbose=True)
    run(wt, "review", "10001", verbose=True)
    assert "未提交" in run(wt, "delivery", "10001", reject=True)
    for name in ("api", "web"):
        repo = group / name
        run("git", "add", "example.md", cwd=repo)
        run("git", "commit", "-qm", "example", cwd=repo)
        run("git", "push", "-q", "-u", "origin", "HEAD", cwd=repo)
        run(wt, "verify", "10001", "--repo", name, "--run")
    run(wt, "delivery", "10001", verbose=True)
    run(wt, "qa", "api", "--create")
    assert Path(run(wt, "qa", "api")) == root / "worktrees/integration-qa/api"
    run(wt, "archive", "10001")
    run(wt, "finish", "10001", verbose=True)
    run(wt, "restore", "10001", "--to", home / "restored")
    for name in ("api", "web"):
        saved = home / "restored" / group.name / name / "example.md"
        assert saved.read_bytes() == (group / name / "example.md").read_bytes()
    run(wt, "cleanup", "--plan", verbose=True)
    print("双仓离线演示通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        demo(Path(directory).resolve())
