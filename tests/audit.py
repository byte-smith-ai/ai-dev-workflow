"""公开前检查已跟踪内容和历史，不能替代人工审核。仅输出文件名和风险类别。"""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RULES = {
    "本机路径": re.compile(r"/(?:Users|home)/[a-zA-Z0-9_.-]+/"),
    "私网地址": re.compile(r"\b(?:10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b"),
    "疑似凭据": re.compile(r"(?:gh[pousr]_[\w]{25,}|github_pat_[\w]{30,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|https?://[^/\s]+:[^/\s]+@)"),
    "疑似口令赋值": re.compile(r'''(?i)\b(?:password|secret|token|api_key)\s*[:=]\s*(?!re\.compile\()['"]?[a-z0-9/+_.=-]{10,}'''),
    "疑似真实编号": re.compile(r"(?<![\w])\d{9,}(?![\w])"),
    "疑似个人邮箱": re.compile(r"[\w.+-]+@(?!(?:users\.noreply\.github\.com|example\.invalid)\b)[\w.-]+\.[a-zA-Z]{2,}"),
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check(text, label):
    for name, pattern in RULES.items():
        if pattern.search(text):
            sys.exit(f"{label} 包含{name}，请核对")


def main():
    if git("status", "--porcelain", "-uno"):
        sys.exit("请先核对未提交的跟踪文件，在清洁版本执行检查")
    seen = set()
    commits = git("rev-list", "HEAD").decode().splitlines()
    for commit in commits:
        check(git("show", "-s", "--format=%an %ae %cn %ce %B", commit).decode(), commit[:10])
        for item in git("ls-tree", "-r", "-z", commit).decode().split("\0"):
            if not item:
                continue
            meta, path = item.split("\t", 1)
            mode, kind, blob = meta.split()
            if mode not in ("100644", "100755") or kind != "blob":
                sys.exit(f"拒绝链接或子模块 {path}")
            if re.search(r"(?i)(?:^|/)(?:\.env|\.ssh|\.git-credentials)|\.(?:key|pem|sql|log|db|zip|bundle|gz|xlsx?)$", path):
                sys.exit(f"不应发布的文件 {path}")
            check(path, "路径")
            if blob not in seen:
                check(git("cat-file", "blob", blob).decode(), commit[:10] + " " + path)
                seen.add(blob)
    for path in git("ls-files", "-z").decode().split("\0"):
        if not path.endswith(".md"):
            continue
        doc = ROOT / path
        for link in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
            if not link.startswith(("https://", "#")) and not (doc.parent / link.split("#")[0]).resolve().exists():
                sys.exit(f"无效链接 {path} {link}")
    print(f"已检查 {len(commits)} 个提交、{len(seen)} 个不同文件版本和当前文档链接")


if __name__ == "__main__":
    main()
