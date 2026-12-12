"""按需求汇总本地引用，所有命令均只读。"""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import re
import subprocess

from settings import INTEGRATIONS, MAIN, TRACKING, topic
from tasks import ARCHIVES, BASE, local_branches, projects, refs, task_rows
from workspace import SHARED, busy, changes, containing, git, inventory, location, pending, repositories, task_branch


def inspect(repo, row):
    p, b, h = row["path"], row["branch"], row["HEAD"]
    if ("prunable" in row or not (p / ".git").is_file() or p.resolve() != p
            or Path(git(p, "rev-parse", "--path-format=absolute", "--git-common-dir")) != repo / ".git"
            or git(p, "rev-parse", "HEAD") != h):
        return "登记异常", 0, location(row)
    files = changes(p)
    count = len(list(pending(repo, p, files)))
    size = int(subprocess.check_output(["du", "-sk", str(p)]).split()[0])
    remote = refs(repo, TRACKING)
    included = containing(repo, h)
    merged = MAIN in included
    same = remote.get(TRACKING + "/" + b) == h
    status = "同名一致" if same else "其他引用可达" if included else "未见远端包含"
    extra = []
    if len(files) > count:
        extra.append(f"重复指令 {len(files)-count}")
    if BASE in remote:
        unique = git(p, "rev-list", "--count", BASE + ".." + h)
        extra.append(f"HEAD 已入 {MAIN}" if merged else f"未入 {MAIN} {unique} 提交")
    else:
        extra.append(f"缺少 {MAIN} 基线")
    if busy(p) or "locked" in row or SHARED not in p.parents:
        risk = "占用或路径异常"
    elif p.parent.name in INTEGRATIONS:
        risk = "固定集成"
    elif files:
        risk = "保护改动" if count else "复核重复指令"
    elif not task_branch(b):
        risk = "公共分支或游离"
    elif merged and topic(b):
        risk = "已合入待复核"
    elif same:
        risk = "已对齐待确认"
    else:
        risk = "保留独有历史"
    if git(p, "ls-files", "-oi", "--exclude-standard", "--directory", "--no-empty-directory"):
        extra.append("含忽略文件")
    return risk, size, "  ".join([location(row), b or "detached", h[:10], f"改动 {count}", status, *extra])


def check_scope(rows):
    group = rows[0][1]["path"].relative_to(SHARED).parts[0]
    ids = set(re.findall(r"(?<![a-zA-Z0-9])\d+(?![a-zA-Z0-9])", group))
    names = {row["branch"] for _, row in rows if row["branch"]}
    known = {(r, row["branch"]) for r, row in rows}
    for r in projects([]):
        lines = git(r, "for-each-ref", "--format=%(refname)", "refs/heads", TRACKING)
        for b in sorted({s.removeprefix("refs/heads/").removeprefix(TRACKING + "/") for s in lines.splitlines()}):
            if (r, b) not in known and (b in names or ids.intersection(re.split(r"[/_-]", b))):
                print("登记外同名或同编号分支，复核范围", r.name, b)
    paths = sorted(p.name for p in ARCHIVES.glob("*.zip") if p.name.startswith(group + "--"))
    print("同组文件快照", " ".join(paths) or "未找到")
    for r, row in rows:
        saved = [ref for ref, h in refs(r, "refs/archive").items() if h == row["HEAD"]]
        print(r.name, "指向当前 HEAD 的归档", " ".join(saved) or "未找到")
    print("另核对 README 涉及仓库、验收、进程、reflog、忽略文件和嵌套仓库。快照需验证内容和时间。")


def report(action, task=None):
    rows = task_rows(task) if task else [(r, row) for r in repositories() for row in inventory(r) if row["path"] != r]
    rows.sort(key=lambda pair: location(pair[1]))
    print("只读，本地跟踪引用不能证明远端当前状态。大小为目录占用估算，回收前需核对备份和授权。")
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda pair: inspect(*pair), rows))
    if action == "cleanup":
        results.sort(key=lambda item: item[0])
    sizes = Counter()
    for risk, size, line in results:
        sizes[risk] += size
        print(f"[{risk}] {line}  {size/1024:.1f} MiB")
    print(f"共 {len(rows)} 个工作区，{sum(sizes.values())/1024:.1f} MiB")
    if action == "finish":
        check_scope(rows)
    if action == "cleanup":
        print(f"已合入待复核目录约 {sizes['已合入待复核']/1024:.1f} MiB，保留本地分支可重新检出已提交文件")
        for r in projects([]):
            remote = refs(r, TRACKING)
            for b, h, _, _, active, merged in local_branches(r):
                if active or not topic(b):
                    continue
                source = f"已入 {MAIN}" if merged else "同名引用一致" if remote.get(TRACKING + "/" + b) == h else "需保护"
                print("未检出分支", source, r.name, b, h[:10])
            for line in git(r, "stash", "list", "--format=%gd %h %cs").splitlines():
                print("保留 stash", r.name, line)
