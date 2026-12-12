"""从现有需求资料和工作区生成只读汇总，不推断业务验收。"""
from collections import defaultdict
import re
import subprocess

from settings import TRACKING
from tasks import BASE, file_changes, merge_base, progress, refs
from validation import last_check
from workspace import busy, changes, containing, git, location, pending, task_branch

TASK = r"(?:T\d+(?:[.-]\d+)*|M\d+(?:\.\d+)+|Phase \d+)"
ITEM = re.compile(r"(?<![\w.-])([AR])(\d{2,4})(?:\s*[-–—~～至]\s*\1?(\d{2,4}))?(?![A-Za-z0-9-])")
REPO = re.compile(r"(?<![\w-])[a-zA-Z][a-zA-Z0-9_.-]*(?![\w-])")


def items(text):
    for prefix, start, end in ITEM.findall(text):
        if end and 0 <= int(end) - int(start) <= 200:
            for n in range(int(start), int(end) + 1):
                yield prefix + str(n).zfill(len(start))
        else:
            yield prefix + start


def lines(path):
    if not path.is_file() or path.resolve() != path:
        return
    fence = None
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if line.startswith(("```", "~~~")):
            if fence is None:
                fence = line[:3]
            elif line.startswith(fence):
                fence = None
            continue
        if not fence and line:
            yield number, re.sub(r"[\x00-\x1f\x7f*`]", "", line)


def definitions(path, tasks, criteria, mapping, scopes):
    current = None
    header = []
    acceptance = False
    history = 0
    for number, line in lines(path):
        head = re.match(r"^(#+) (.*)", line)
        if head:
            level, title = len(head[1]), head[2]
            if history and level <= history:
                history = 0
            if re.search("历史|原方案|被替代|已废弃", title):
                history = level
            acceptance = bool(re.search("验收条件|验收标准|迁移验收项|验收清单", title))
            current = None
            header = []
        if history:
            continue
        cells = [v.strip() for v in line.strip("|").split("|")] if line.startswith("|") else []
        if cells and cells[0] in ("编号", "任务编号", "任务 ID", "任务", "ID"):
            header = cells
            continue
        text = cells[0] if cells else re.sub(r"^(?:#+ |[-+] |\d+[.)] |\[[ xX]\] )+", "", line)
        criterion = re.match(r"^([AR]\d{2,4})(?![\w.-])", text)
        if criterion and (acceptance or cells and path.name == "README.md"):
            name = cells[1] if len(cells) > 1 else text[criterion.end():].lstrip(" ：:·")
            criteria.setdefault(criterion[1], (name, path.name, number))
            continue
        task = re.match(rf"^(?:Step \d+\s*[（(])?({TASK})(?![\d.-])", text)
        if task and (cells or head or line.startswith(("-", "+", "["))):
            key = task[1]
            if cells:
                fields = dict(zip(header, cells))
                name = next((fields[k] for k in ("开发任务", "任务内容", "任务名称", "任务", "描述") if k in fields), "")
                name = name or (cells[1] if len(cells) > 1 else "")
                mapping[key].update(items(line))
                scopes[key].update(REPO.findall(fields.get("仓库", "")))
                current = None
            else:
                name = text[task.end():].lstrip(" ：:·）)")
                current = key
                mapping[key].update(items(name))
            tasks.setdefault(key, (name, path.name, number))
        elif current:
            if re.search("对应验收|关联验收|验收映射|验收编号|验收项", line):
                mapping[current].update(items(line))
            if "仓库" in line:
                scopes[current].update(REPO.findall(re.split("[：:]", line)[-1]))


def evidence(path):
    results = defaultdict(list)
    release = []
    keys = set()
    for n, line in lines(path):
        if line.startswith("#"):
            if line.startswith("## ") or re.search(r"^#+ \d{4}-\d\d-\d\d", line):
                keys = set()
            if not re.search("测试计划|用例矩阵|待执行", line):
                keys.update(re.findall(TASK, line))
                keys.update(items(line))
        if re.match(r"^- (任务及验收编号|任务编号|对应验收|验收编号|关联验收)[：:]", line):
            keys.update(re.findall(TASK, line))
            keys.update(items(line))
        if re.match(r"^- (Task ID 与提交结果|平台完成结果|技术验证与业务验收)[：:]", line, re.I):
            release.append(f"L{n} {line[2:100]}")
        label = re.match(r"^- (?:结论|验证结果|验收结果)[：:]\s*(.+)", line)
        if label:
            result = label[1][:90]
        elif line.startswith("|"):
            cells = [v.strip() for v in line.strip("|").split("|")]
            status = re.match(r"^(PASS|FAIL|未通过|已通过|未验证|阻塞|通过)", cells[-1])
            if status:
                for key in items(cells[0] + " " + cells[1]) if len(cells) > 2 else items(cells[0]):
                    results[key].append(f"L{n} {cells[0]} {status[1]}")
            continue
        else:
            counts = re.findall(r"\d+\s*项(?:全部)?通过|\d+\s*项[^，。]{0,20}跳过", line)
            if not counts:
                continue
            result = "、".join(counts)
        for key in keys or {"未标号"}:
            results[key].append(f"L{n} {result}")
    return results, release


def documents(readme, brief):
    tasks, criteria, mapping, scopes = {}, {}, defaultdict(set), defaultdict(set)
    for path in (readme, readme.with_name("方案.md")):
        definitions(path, tasks, criteria, mapping, scopes)
    results, release = evidence(readme.with_name("实施与验收.md"))
    linked = set().union(*mapping.values())
    print(f"实施任务 {len(tasks)} 项 · 验收条件 {len(criteria)} 项 · 已关联 {len(linked & criteria.keys())} 项")
    if not brief:
        for definitions_by_id in (tasks, criteria):
            for key, (name, file, n) in definitions_by_id.items():
                links = "、".join(sorted(mapping.get(key, [])))
                print(f"  {key} {name[:56]}" + (f" → {links}" if links else "") + f"  {file}:{n}")
    for label, missing in (("未关联任务", criteria.keys() - linked), ("未定义验收", linked - criteria.keys()),
                           ("未映射验收的任务", [k for k in tasks if not mapping[k]])):
        if missing:
            print(label, "、".join(sorted(missing)))
    if results:
        print("文档验证摘录（实施与验收.md，历史证据，未核对当前版本）")
        for key, notes in results.items():
            print(" ", key, "；".join(notes[-1:] if brief else notes))
    else:
        print("实施与验收.md 未提取到明确验证结果")
    for note in release[-3:]:
        print("文档交付记录", note)
    return scopes


def summary(group, rows, brief=False):
    print("需求", group)
    readme = progress(group)
    scopes = documents(readme, brief) if readme else {}
    if not rows:
        if not readme:
            raise ValueError("未找到唯一需求文档或工作区")
        print("未登记工作区，代码、当前验证与交付状态未知")
        return
    print("代码与交付（本地 Git 引用，不证明远端现状、部署或业务验收）")
    for repo, row in rows:
        p, head, branch = row["path"], row["HEAD"], row["branch"]
        files = changes(p)
        dirty = list(pending(repo, p, files))
        remote = refs(repo, TRACKING)
        same = remote.get(TRACKING + "/" + branch) == head
        print(f"  {location(row)}  {branch or 'detached'}  {head[:10]}  本地改动 {len(dirty)}")
        related = [key for key, names in scopes.items() if repo.name in names]
        if related:
            print("    方案涉及", "、".join(related))
        if BASE in remote:
            try:
                base = merge_base(p, head)
                commits = git(p, "rev-list", "--count", base + ".." + head)
                changed = file_changes(p, base)
                print(f"    独有提交 {commits}，净变化 {len(changed)} 文件", "、".join(changed[:3]))
            except (ValueError, subprocess.CalledProcessError):
                print("    共同基线不唯一或不可用，范围未知")
        else:
            print("    缺少远端基线，范围未知")
        included = [b for b in containing(repo, head) if not task_branch(b) and b != "HEAD"]
        print("    同名引用" + ("一致" if same else "未对齐或缺失"), "包含 HEAD 的环境分支", "、".join(included) or "未见")
        print("    wt verify", last_check(p))
        if dirty or not task_branch(branch) or busy(p) or "locked" in row:
            print("    需复核未交付改动、分支或占用", "；".join(dirty[:4]))
    missing = set().union(*scopes.values()) - {repo.name for repo, _ in rows}
    if missing:
        print("方案涉及但本组未登记", "、".join(sorted(missing)))
