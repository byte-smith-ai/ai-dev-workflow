#!/usr/bin/env python3
"""共享工作区的定位、检查和创建。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from settings import BASE, DAYS, ENV, INTEGRATIONS, MAIN, REMOTE, ROOT, SHARED, SOURCE, TRACKING, W, topic
RULES = (":(glob)**/AGENTS.md", ":(glob)**/CLAUDE.md")


def git(repo, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repo), *args],
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
    ).decode(errors="surrogateescape").rstrip("\n")


def inventory(repo):
    for block in git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        if block:
            row = dict(field.partition(" ")[::2] for field in block.split("\0"))
            row["path"] = Path(row["worktree"])
            row["branch"] = row.get("branch", "").removeprefix("refs/heads/")
            yield row


def repositories():
    for marker in sorted(ROOT.glob("*/.git")):
        repo = marker.parent
        if repo in (SOURCE, SHARED, W["docs"]) or repo.is_symlink() or marker.is_symlink() or not marker.is_dir():
            continue
        if (repo / "config/default.toml").is_file() and (repo / "bin/wt").is_file():
            continue
        if not W["repositories"] or repo.name in W["repositories"]:
            yield repo


def location(row):
    p = row["path"]
    return str(p.relative_to(SHARED)) if SHARED in p.parents else str(p)


def changes(p):
    return git(p, "status", "--porcelain", "-uall", "--ignore-submodules=none").splitlines()


def pending(repo, path, files):
    for line in files:
        local = path / line[3:]
        original = repo / line[3:]
        if (repo != path and line.startswith("?? ") and local.name in ("AGENTS.md", "CLAUDE.md")
                and local.is_file() and original.is_file() and local.resolve() == local
                and original.resolve() == original and local.read_bytes() == original.read_bytes()):
            continue
        yield line


def containing(repo, head):
    return git(repo, "for-each-ref", "--contains=" + head, "--format=%(refname:strip=3)", TRACKING).splitlines()


def task_branch(branch):
    if not branch or branch in ("main", "master", MAIN) or re.match(r"^release(?:_|$)", branch):
        return False
    return not any(re.fullmatch(re.escape(prefix) + r"(?:_\d+(?:\.\d+)+)?", branch)
                   for prefix in INTEGRATIONS.values())


def busy(p):
    admin = Path(git(p, "rev-parse", "--absolute-git-dir"))
    return any((admin / marker).exists() for marker in (
        "index.lock", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_LOG"
    ))


@contextmanager
def exclusive_directory(p):
    fd = os.open(p, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(f"已有 wt 写入进程 {p}") from None
        yield
    finally:
        os.close(fd)


@contextmanager
def writer(p):
    """仅约束通过 wt 运行的本地写入。进程退出自动释放，QA 集成不参与。"""
    if p.parent == SHARED / ENV["qa_directory"]:
        yield
        return
    with exclusive_directory(git(p, "rev-parse", "--absolute-git-dir")):
        yield


def moved_scripts(p):
    folder = p / "node_modules/.bin"
    if not folder.is_dir() or folder.is_symlink() or folder.parent.is_symlink():
        return 0
    stale = 0
    for script in folder.iterdir():
        if script.is_file() and not script.is_symlink() and script.stat().st_size < 131072:
            for line in script.read_bytes().splitlines():
                if b"export NODE_PATH=" in line and os.fsencode("/" + SHARED.name + "/") in line and os.fsencode(p) + b"/node_modules/" not in line:
                    stale += 1
                    break
    return stale


def report(repo, row, action):
    p, branch = row["path"], row["branch"]
    label = f"{location(row)}  {branch or '@' + row['HEAD'][:10]}"
    if "prunable" in row or not (p / ".git").exists():
        return label + " 登记失效，需查历史"
    if action == "list":
        return label + (" 锁定" if "locked" in row else "")
    if Path(git(p, "rev-parse", "--show-toplevel")) != p:
        raise ValueError(f"工作区路径异常 {p}")
    files = changes(p)
    hints = []
    if "locked" in row:
        hints.append("锁定")
    if busy(p):
        hints.append("Git 操作未完成")
    if files:
        staged = sum(f[0] not in " ?" for f in files)
        count = len(list(pending(repo, p, files)))
        if count:
            hints.append(f"改动 {count}，含暂存 {staged}")
        if count < len(files) and action != "doctor":
            hints.append(f"重复指令 {len(files) - count}")
    if p != repo and SHARED not in p.parents:
        hints.append("目录在共享区外")
    if p != repo and branch == MAIN:
        hints.append(f"占用主仓 {MAIN}")
    if action == "doctor":
        count = moved_scripts(p)
        if count:
            hints.append(f"{count} 个 pnpm 启动脚本仍引用其他工作区")
        if files and (staged >= 20 or sum(f.startswith("D ") for f in files) >= 5):
            hints.append("大量暂存或删除，提交前核对 git diff --cached --stat")
        if p.parent.name in INTEGRATIONS:
            env = re.escape(INTEGRATIONS[p.parent.name])
            if not re.fullmatch(env + r"(?:_\d+(?:\.\d+)+)?", branch):
                hints.append("集成目录与环境分支不符")
        if p == repo:
            names = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads/" + MAIN, BASE).splitlines()
            if branch != MAIN and BASE in names:
                hints.append(f"主仓未在 {MAIN}")
            if "refs/heads/" + MAIN in names and BASE in names:
                ahead, behind = git(repo, "rev-list", "--left-right", "--count", "refs/heads/" + MAIN + "..." + BASE).split()
                if ahead != "0" or behind != "0":
                    hints.append(f"{MAIN} 本地独有 {ahead}，落后 {behind}")
        return label + "  " + "；".join(hints) if hints else ""
    if action == "cleanup" and p.parent.name in INTEGRATIONS:
        return
    refs = containing(repo, row["HEAD"])
    if action == "status":
        state = f"HEAD 已入 {MAIN}" if MAIN in refs else ("远端引用可达" if refs else "未见远端包含")
        return "  ".join((label, row["HEAD"][:10], state, "；".join(hints) or "干净"))
    notes = []
    if not hints and MAIN in refs and task_branch(branch) and topic(branch):
        ignored = git(p, "ls-files", "-oi", "--exclude-standard", "--directory", "--no-empty-directory")
        notes.append("复核回收 " + label + (" 含忽略文件" if ignored else ""))
    elif not files and "locked" not in row and not refs:
        notes.append("保留，未见远端包含 " + label)
    log = Path(git(p, "rev-parse", "--absolute-git-dir")) / "logs/HEAD"
    if log.exists() and datetime.fromtimestamp(log.stat().st_mtime) < datetime.now() - timedelta(days=DAYS["inactive_worktree_days"]):
        notes.append("复核活跃度（HEAD 日志超过阈值） " + label)
    return "\n".join(notes)


def old_refs(repo):
    cutoff = (datetime.now() - timedelta(days=DAYS["inactive_branch_days"])).date().isoformat()
    for line in git(repo, "stash", "list", "--date=short", "--format=%gd %h").splitlines():
        if line[7:17] < (datetime.now() - timedelta(days=DAYS["stash_review_days"])).date().isoformat():
            print("复核 stash", repo.name, line)
    if not git(repo, "for-each-ref", BASE):
        return
    lines = git(repo, "for-each-ref", "--merged=" + BASE, "--format=%(refname:strip=2)%09%(worktreepath)", "refs/heads")
    for line in lines.splitlines():
        b, active = line.split("\t", 1)
        if active or not topic(b):
            continue
        log = repo / ".git/logs/refs/heads" / b
        if log.exists() and datetime.fromtimestamp(log.stat().st_mtime).date().isoformat() < cutoff:
            print("复核旧分支（已合入，分支日志超过阈值）", repo.name, b)


def find(action, query):
    matched = []
    for repo in repositories():
        for row in inventory(repo):
            if row["path"] == repo and action != "doctor":
                continue
            if not query or query in location(row) or query == row["branch"]:
                matched.append((repo, row))
        if action == "cleanup" and repo.parent == ROOT:
            old_refs(repo)
    if action == "open":
        paths = {x["path"] for _, x in matched if "prunable" not in x and (x["path"] / ".git").exists()}
        if not paths:
            raise ValueError("没有找到可用的工作区")
        if len(paths) == 1:
            print(paths.pop())
        elif len({p.parent for p in paths}) == 1 and next(iter(paths)).parent != SHARED:
            print(next(iter(paths)).parent)
        else:
            raise ValueError("匹配多个目录，请指定更完整的名称\n" + "\n".join(map(str, sorted(paths))))
        return
    matched.sort(key=lambda pair: location(pair[1]))
    with ThreadPoolExecutor(4) as pool:
        for result in pool.map(lambda pair: report(*pair, action), matched):
            if result:
                print(result)
    if query and not matched:
        raise ValueError("没有匹配的工作区")


def source(name):
    if not name:
        common = Path(git(Path.cwd(), "rev-parse", "--path-format=absolute", "--git-common-dir"))
        if common.parent.parent != ROOT:
            raise ValueError("请在项目仓库内执行，或显式指定仓库名")
        name = common.parent.name
    repo = ROOT / name
    if repo not in repositories() or repo.resolve() != repo:
        raise ValueError(f"无效的主仓库 {name}")
    return repo


def public_branch(names, env, explicit):
    qa = env == ENV["qa_prefix"]
    versions = [b for b in names if re.fullmatch(re.escape(env) + r"_\d+(?:\.\d+)+", b)]
    if explicit:
        if explicit not in names or explicit not in [env, *versions]:
            raise ValueError(f"无法确认 {env} 公共分支 {explicit}")
        return explicit
    if qa:
        if env in names:
            return env
        if versions:
            return max(versions, key=lambda b: tuple(map(int, b[len(env)+1:].split("."))))
    elif len(versions) == 1:
        return versions[0]
    raise ValueError(f"请用 --branch 指定已确认的 {env} 公共分支，可选 {versions}")


def copy_rules(repo, dest):
    for mode in (["--ignored"], []):
        files = git(repo, "ls-files", "-z", "--others", *mode, "--exclude-standard", "--", *RULES)
        for path in filter(None, files.split("\0")):
            src, dst = repo / path, dest / path
            if {"node_modules", "target", "dist"}.intersection(src.relative_to(repo).parts):
                continue
            if os.path.lexists(dst) or git(dest, "ls-files", "--", path):
                continue
            if src.resolve() != src or dst.resolve() != dst or not src.is_file():
                raise ValueError(f"指令路径异常 {path}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            with src.open("rb") as original, dst.open("xb") as new:
                shutil.copyfileobj(original, new)


def provide(repo, group, env=None, explicit=None, create=True, number=None):
    path = SHARED / group / repo.name
    if group in INTEGRATIONS and not env:
        raise ValueError("需求目录和集成目录冲突")
    if path.resolve() != path:
        raise ValueError(f"拒绝通过符号链接创建或复用 {path}")
    rows = list(inventory(repo))
    existing = next((x for x in rows if x["path"] == path), None)
    if existing:
        b = existing["branch"]
        if "prunable" in existing or "locked" in existing or not (path / ".git").is_file():
            raise ValueError(f"工作区不可用 {path}")
        matches = re.fullmatch(re.escape(env) + r"(?:_\d+(?:\.\d+)+)?", b) if env else number in re.split(r"[/_-]", b)
        if not matches or (explicit and b != explicit):
            raise ValueError(f"目标分支不匹配 {path} [{b}]")
        if Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")) != repo / ".git":
            raise ValueError(f"工作区归属异常 {path}")
        if busy(path) or (env and any(pending(repo, path, changes(path)))):
            raise ValueError(f"工作区存在未完成的 Git 操作或集成目录有改动 {path}")
        print(f"复用 {b}", file=sys.stderr)
        print(path)
        return
    if not create or os.path.lexists(path):
        raise ValueError(f"未找到可用工作区 {path}，请检查占用或显式创建")
    for row in rows:
        if number and number in re.split(r"[/_-]", row["branch"]):
            raise ValueError(f"已有同编号工作区 {row['path']}，请先核对")
    if changes(repo):
        print(f"主仓有本地改动，新工作区基于 Git 引用 {repo}", file=sys.stderr)
    remote = git(repo, "ls-remote", "--heads", REMOTE, env or group, env + "_*" if env else MAIN)
    names = {line.split("refs/heads/", 1)[1] for line in remote.splitlines()}
    branch = public_branch(names, env, explicit) if env else group
    if not env and not task_branch(branch):
        raise ValueError("请勿用公共分支命名需求")
    for row in rows:
        if row["branch"] == branch:
            raise ValueError(f"{branch} 已占用 {row['path']}，请复用")
    local = git(repo, "for-each-ref", "--format=%(refname:strip=2)", "refs/heads").splitlines()
    base = branch if branch in names else MAIN
    if branch in local and branch not in names:
        if env:
            raise ValueError(f"请核对集成分支 {branch}")
        start = branch
    else:
        if base not in names:
            raise ValueError(f"远端缺少基线 {base}")
        git(repo, "fetch", "--no-tags", "--no-prune", "--no-recurse-submodules", REMOTE,
            f"refs/heads/{base}:{TRACKING}/{base}")
        start = TRACKING + "/" + base
        if branch in local:
            if git(repo, "rev-parse", branch) != git(repo, "rev-parse", start):
                raise ValueError(f"本地与远端 {branch} 不一致，先核对独有提交")
            start = branch
    expected = git(repo, "rev-parse", "--verify", start + "^{commit}")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = [] if branch in local else ["--track" if base == branch else "--no-track", "-b", branch]
    git(repo, "worktree", "add", *flags, str(path), start)
    if git(path, "branch", "--show-current") != branch or git(path, "rev-parse", "HEAD") != expected:
        raise ValueError(f"创建后分支或基线异常，保留目录 {path}")
    copy_rules(repo, path)
    print(path)
