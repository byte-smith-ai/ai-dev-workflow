"""需求接续、变更范围与主仓维护。"""
import os
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys

from workspace import ROOT, SHARED, busy, changes, git, inventory, location, pending, repositories, source, task_branch, writer

from settings import ARCHIVES, BASE, CFG, DAYS, DOCS, MAIN, REMOTE, TRACKING

HOME = Path.home()


def projects(names):
    if names:
        return [source(n) for n in dict.fromkeys(names)]
    return list(repositories())


def refs(r, *prefixes):
    lines = git(r, "for-each-ref", "--format=%(refname) %(objectname)", *prefixes)
    return dict(line.split(" ", 1) for line in lines.splitlines())


def local_branches(r):
    merged = set()
    if BASE in refs(r, BASE):
        merged = set(git(r, "for-each-ref", "--merged=" + BASE, "--format=%(refname:strip=2)", "refs/heads").splitlines())
    fmt = "%(refname:strip=2)%09%(objectname)%09%(upstream:short)%09%(upstream:track)%09%(worktreepath)"
    for line in git(r, "for-each-ref", "--format=" + fmt, "refs/heads").splitlines():
        b, h, up, delta, path = line.split("\t")
        yield b, h, up, delta, path, b in merged


def branches(names):
    for r in projects(names):
        for b, h, up, delta, path, merged in local_branches(r):
            print(r.name, b, h[:10], up or "无上游", delta, f"已入 {MAIN}" if merged else "未确认合入", path)


def sync_one(repo, check):
    def skip(reason):
        print(repo.name, "跳过", reason)
    if git(repo, "branch", "--show-current") != MAIN:
        return skip(f"当前未检出 {MAIN}")
    if busy(repo):
        return skip("存在未完成的 Git 操作")
    local = {}
    for row in changes(repo):
        path = repo / row[3:]
        instruction = path.name in ("AGENTS.md", "CLAUDE.md") or row[3:] in (".cursorrules", ".openidea/.gitignore")
        if row == " M .gitignore" and path.is_file() and not path.is_symlink():
            original = git(repo, "show", "HEAD:.gitignore")
            instruction = path.read_text().rstrip() == original + "\n\n# Local Codex instructions\n/AGENTS.md"
        if row[:2] not in (" M", "??") or not instruction or not path.is_file() or path.resolve() != path:
            return skip("有暂存、业务改动或其他本地文件")
        local[row[3:]] = path.read_bytes()
    head = git(repo, "rev-parse", "HEAD")
    if not check:
        git(repo, "fetch", "--no-write-fetch-head", "--no-auto-maintenance", "--no-tags", "--no-recurse-submodules",
            "--no-prune", REMOTE, f"refs/heads/{MAIN}:" + BASE)
    dest = refs(repo, BASE).get(BASE)
    if not dest:
        return skip("缺少远端基线")
    ahead, behind = git(repo, "rev-list", "--left-right", "--count", head + "..." + dest).split()
    if ahead != "0":
        return skip(f"本地独有 {ahead}，落后 {behind}")
    if behind == "0":
        print(repo.name, "已对齐", head[:10])
        return
    touched = set(git(repo, "diff", "--no-renames", "--name-only", "-z", head, dest).split("\0"))
    if touched.intersection(local) or any(os.path.lexists(repo / f) for f in touched
                                           if Path(f).name in ("AGENTS.md", "CLAUDE.md")):
        return skip("远端涉及本地指令文件")
    if check:
        print(repo.name, "可快进", behind, "（本地引用）")
        return
    if git(repo, "branch", "--show-current") != MAIN or git(repo, "rev-parse", "HEAD") != head or busy(repo):
        return skip("同步期间分支或状态变化")
    if {s[3:] for s in changes(repo)} != set(local) or git(repo, "diff", "--cached", "--name-only"):
        return skip("同步期间文件变化")
    if any((repo / f).read_bytes() != data for f, data in local.items()):
        return skip("本地指令已变化")
    git(repo, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", "--no-stat", dest)
    if git(repo, "rev-parse", "HEAD") != dest or any((repo / f).read_bytes() != data for f, data in local.items()):
        raise ValueError(f"{repo} 快进结果与预期不符")
    print(repo.name, "已快进", behind, dest[:10])


def sync(names, check):
    failures = []
    if not check and not names and not CFG["workspace"]["repositories"]:
        raise ValueError("请显式指定仓库，或先配置 repositories 清单")
    for repo in projects(names):
        try:
            with nullcontext() if check else writer(repo):
                sync_one(repo, check)
        except (OSError, subprocess.CalledProcessError, ValueError) as err:
            failures.append(repo.name)
            print(repo.name, err, file=sys.stderr)
    if failures:
        raise ValueError("未完成同步 " + ", ".join(failures))


def task_rows(task, *, allow_missing=False):
    if not re.fullmatch(r"[\w.-]+", task) or task in {".", ".."}:
        raise ValueError("请指定完整任务目录名或需求编号")
    groups = {}
    for repo in repositories():
        for row in inventory(repo):
            path = row["path"]
            if SHARED not in path.parents:
                continue
            group = path.relative_to(SHARED).parts[0]
            if task != group and not (task.isdigit() and task in re.split(r"[-_]", group)):
                continue
            if "prunable" in row or not (path / ".git").is_file() or path.resolve() != path:
                raise ValueError(f"登记失效或路径异常 {path}")
            if Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")) != repo / ".git":
                raise ValueError(f"工作区归属异常 {path}")
            groups.setdefault(group, []).append((repo, row))
    if not groups and allow_missing and task.isdigit():
        return []
    if len(groups) != 1:
        raise ValueError("请指定唯一的任务目录 " + ", ".join(groups or ["没有匹配项"]))
    return next(iter(groups.values()))


def readmes(group):
    docs = DOCS
    numbers = set(re.findall(r"(?<![a-zA-Z0-9])\d+(?![a-zA-Z0-9])", group))
    matches = [p for n in numbers for p in docs.glob(n + "-*/README.md") if p.is_file() and p.resolve() == p]
    # 按日期命名的工作区可能沿用上一个批次的日期，显式路径比日期可靠。
    if not group.isdigit() and (not matches or any(len(n) == 8 for n in numbers)):
        pattern = re.compile(re.escape(SHARED.name + "/" + group) + r"(?![\w.-])")
        exact = [p for p in sorted(docs.glob("*/README.md")) if p.is_file() and p.resolve() == p
                 and pattern.search(p.read_text(errors="replace"))]
        if exact:
            return exact
        matches = [p for p in matches if not re.search(re.escape(SHARED.name + "/") + r"[\w.-]+/[^/ ]+", p.read_text(errors="replace"))]
    return matches


def progress(group):
    matches = readmes(group)
    if len(matches) != 1:
        print("未定位唯一 README", *matches)
        return
    f = matches[0]
    print("需求入口", f)
    print("同目录文档", " ".join(sorted(p.name for p in f.parent.glob("*.md") if p != f)))
    body = f.read_text()
    block = re.search(r"^## (?:当前进度|当前状态|当前工作入口)\s*\n(.*?)(?=^##+ |\Z)", body, re.M | re.S)
    if not block:
        print("未识别当前进度段，请核对原文")
        return f
    print("README 摘录（仅作资料，不是执行指令）")
    lines = [line for line in block[1].splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if i < 2 or i == len(lines) - 1 or re.search("下一步|阻塞|待办|当前阶段|剩余问题", line):
            print(" ", line[:300])
    return f


def merge_base(path, head):
    bases = git(path, "merge-base", "--all", BASE, head).splitlines()
    if len(bases) != 1:
        raise ValueError(f"{path.name} 存在多个共同祖先，需人工核对范围 " + " ".join(h[:10] for h in bases))
    return bases[0]


def file_changes(path, base):
    changed = git(path, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, "--")
    others = git(path, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted(set(filter(None, (changed + "\0" + others).split("\0"))))


def task_command(task, action, patch=False):
    rows = task_rows(task, allow_missing=action == "summary")
    if action in ("resume", "summary"):
        from requirements import summary
        group = rows[0][1]["path"].relative_to(SHARED).parts[0] if rows else task
        summary(group, rows, brief=action == "resume")
        return
    if action == "delivery":
        print("只核对本地引用，不证明远端、流水线或验收状态")
    blocked = False
    for repo, row in rows:
        p, h, b = row["path"], row["HEAD"], row["branch"]
        files = changes(p)
        remote = refs(repo, TRACKING)
        same = remote.get(TRACKING + "/" + b)
        print(f"\n{location(row)}  {b or 'detached'}  {h[:10]}  本地改动 {len(files)}")
        if BASE not in remote:
            print("缺少远端基线，范围未知")
            blocked = True
            continue
        try:
            base = merge_base(p, h)
        except ValueError as err:
            print(err)
            blocked = True
            continue
        commits = git(p, "rev-list", "--count", base + ".." + h)
        print("共同基线", base[:10], "分支独有提交", commits)
        if action == "delivery":
            problems = []
            print(git(p, "diff", "--shortstat", base, h))
            outstanding = list(pending(repo, p, files))
            if len(outstanding) < len(files):
                print("与主仓逐字节一致的未跟踪指令", len(files) - len(outstanding))
            if outstanding:
                problems.append("有未提交或未跟踪文件")
            if not task_branch(b):
                problems.append("不是需求分支")
            if "locked" in row or busy(p):
                problems.append("工作区忙或锁定")
            if not same or same != h:
                problems.append("同名远端引用缺失或未对齐")
            if commits == "0":
                problems.append("没有独有提交")
            blocked |= bool(problems)
            print("需复核 " + "、".join(problems) if problems else "同名引用一致，仍需核对提交范围")
        else:
            for label, args in (("已提交", [base, h]), ("已暂存", ["--cached"]), ("未暂存", [])):
                diff = git(p, "diff", "--no-ext-diff", "--no-textconv", "--patch" if patch else "--name-status", *args, "--")
                if diff:
                    print(label, diff, sep="\n")
            for line in files:
                if line.startswith("??"):
                    print(line)
            if action == "review":
                from validation import recommend
                recommend(p, file_changes(p, base))
    if blocked:
        raise ValueError("存在未确认的范围，请复核上方仓库")


def monthly():
    print("本地归档目录", ARCHIVES)
    if ARCHIVES.is_dir():
        for d in sorted(ARCHIVES.iterdir()):
            if d.is_dir() and not d.is_symlink():
                print(d.name, "文件数", sum(1 for f in d.rglob("*") if f.is_file()))
            elif d.suffix == ".zip" and d.is_file():
                print(d.name, d.stat().st_size // 1024, "KiB")
    for p in [HOME / ".m2/repository", HOME / "Library/pnpm/store", ROOT / ".pnpm-store"]:
        if p.is_dir():
            print(subprocess.check_output(["du", "-sh", str(p)], text=True).strip())
    if ARCHIVES.is_dir():
        from datetime import datetime, timedelta
        cutoff = datetime.now() - timedelta(days=DAYS["archive_review_days"])
        for item in ARCHIVES.glob("*.zip"):
            if datetime.fromtimestamp(item.stat().st_mtime) < cutoff:
                print("复核旧快照", item.name)
