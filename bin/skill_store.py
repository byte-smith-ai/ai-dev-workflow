"""技能包保存在独立版本目录，宿主只持有链接。仅切换已登记且未变化的入口。"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import re
import os
from pathlib import Path
import tempfile
import tomllib

from settings import CFG
from skill_sources import build, catalog, fingerprint, NAME, SHA, overlay

HOME = Path.home().resolve()
STORE = HOME / ".local/share/ai-dev-workflow/skill-packs"
HOSTS = {"codex": ".agents/skills", "antigravity": ".gemini/config/skills",
         "claude": ".claude/skills", "gemini": ".gemini/skills"}


def state():
    path = STORE / "installed.json"
    if not os.path.lexists(path):
        return {}
    if path.resolve() != path or not path.is_file():
        raise ValueError("技能安装记录路径异常")
    data = json.loads(path.read_text())
    for key, item in data.items():
        if not NAME.fullmatch(key) or not re.fullmatch("[0-9a-f]{64}" if key == "builtin" else SHA, item["commit"]) or not all(
                NAME.fullmatch(n) for n in item["skills"]) or not all(host in HOSTS for host in item["agents"]):
            raise ValueError(f"技能记录无效 {key}")
        if len(item["digest"]) != 64 or any(c not in "0123456789abcdef" for c in item["digest"]):
            raise ValueError(f"技能摘要无效 {key}")
    return data


def links(packages):
    result = {}
    for key, item in packages.items():
        for host in item["agents"]:
            for name in item["skills"]:
                link = HOME / HOSTS[host] / name
                if link in result:
                    raise ValueError(f"重复入口 {link}")
                result[link] = STORE / key / item["digest"] / "skills" / name
    return result


def native(specs):
    """区分启用的宿主插件与单纯留在缓存中的旧版本。"""
    config = HOME / ".codex/config.toml"
    if config.is_file():
        with config.open("rb") as f:
            plugins = tomllib.load(f).get("plugins", {})
        for key in specs:
            if key != "builtin" and any(n.split("@")[0] == key and v.get("enabled") is True
                                        for n, v in plugins.items() if isinstance(v, dict)):
                yield "codex", key
    for key in specs:
        if key != "builtin" and (HOME / ".gemini/config/plugins" / key / "skills").is_dir():
            yield "antigravity", key


def issues(packages, repair=False):
    for key, item in packages.items():
        root = STORE / key / item["digest"]
        if not root.is_dir() or fingerprint(root) != item["digest"]:
            yield f"技能包缺失或存在本地修改 {key}"
    for link, target in links(packages).items():
        if repair and not os.path.lexists(link):
            continue
        if not link.is_symlink() or link.resolve() != target or not (target / "SKILL.md").is_file():
            yield f"入口偏离或失效 {link}"


@contextmanager
def exclusive():
    if STORE.resolve() != STORE:
        raise ValueError("技能目录含链接")
    STORE.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(STORE, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def activate(old, new, repair=False):
    before, after = links(old), links(new)
    if repair:
        before = {p: dest for p, dest in before.items() if os.path.lexists(p)}
    changed = []
    try:
        for link, target in after.items():
            if before.get(link) == target:
                continue
            link.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if link.parent.resolve() != link.parent:
                raise ValueError(f"入口父目录含链接 {link}")
            if link in before:
                if not link.is_symlink() or link.resolve() != before[link]:
                    raise ValueError(f"入口已变化 {link}")
                link.unlink()
            try:
                link.symlink_to(target, target_is_directory=True)
            except BaseException:
                if link in before and not os.path.lexists(link):
                    link.symlink_to(before[link])
                raise
            changed.append(link)
        problems = list(issues(new))
        if problems:
            raise ValueError("\n".join(problems))
        with tempfile.NamedTemporaryFile("w", dir=STORE, delete=False) as tmp:
            json.dump(new, tmp, indent=2, sort_keys=True)
        os.replace(tmp.name, STORE / "installed.json")
    except BaseException:
        for link in reversed(changed):
            if link.is_symlink() and link.resolve() == after[link]:
                link.unlink()
                if link in before:
                    link.symlink_to(before[link])
        raise


def install(selection, dry_run=False, update=False, overrides=None, repair=False):
    overrides = overrides or {}
    if not CFG["agents"]["skills"] or not CFG["agents"]["enabled"]:
        raise ValueError("请先在工作流配置启用宿主和 Skills")
    specs = catalog()
    previous = state()
    problems = list(issues(previous, repair))
    for host, key in native(specs):
        if key in selection and host in CFG["agents"]["enabled"]:
            problems.append(f"{host} 已有原生 {key} 插件，请只保留一个来源")
    new = dict(previous)
    todo = []
    for key, selected in selection.items():
        if key not in specs:
            raise ValueError(f"未知技能包 {key}")
        spec = specs[key]
        if not selected or not set(selected) <= set(spec["names"]):
            raise ValueError(f"检查技能选择 {key}")
        old = previous.get(key, {})
        aliases = sorted(set(old.get("skills", [])) | {spec["names"][s] for s in selected})
        if not set(aliases) <= set(spec["names"].values()):
            raise ValueError(f"上游移除了已有技能，请人工处理 {key}")
        item = dict(commit=spec["commit"], version=spec["version"], digest=old.get("digest", ""),
                    skills=aliases, agents=sorted(set(CFG["agents"]["enabled"]) | set(old.get("agents", []))))
        if key in overrides:
            path = overrides[key]
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"差异文件不可用 {key}")
            item["overlay"] = hashlib.sha256(path.read_bytes()).hexdigest()
        if old.get("overlay") and key not in overrides:
            raise ValueError(f"{key} 已有个人差异，请使用原个人配置更新")
        if not old or old["commit"] != spec["commit"] or old.get("overlay") != item.get("overlay"):
            if old and not update:
                raise ValueError(f"{key} 已安装版本不同，请先核对后使用 update")
            todo.append(key)
        new[key] = item
        print(key, spec["version"], spec["commit"][:12], len(aliases), "项", ", ".join(item["agents"]))
    before = links(previous)
    for link in links(new):
        if link not in before and (os.path.lexists(link) or link.parent.resolve() != link.parent):
            problems.append(f"保留已有入口或链接 {link}")
        if link not in before and link.parent == HOME / HOSTS["codex"] and os.path.lexists(HOME / ".codex/skills" / link.name):
            problems.append(f"存在同名 Codex 技能 {link.name}")
    if problems:
        raise ValueError("\n".join(problems))
    if dry_run:
        print("只读预览，未下载或写入")
        return
    if new == previous and all(os.path.lexists(p) for p in before):
        print("已安装，无需更新")
        return
    with exclusive(), tempfile.TemporaryDirectory(dir=STORE) as temp:
        if state() != previous:
            raise ValueError("安装清单已改变，请重试")
        for key in todo:
            draft = Path(temp) / key
            build(specs[key], draft)
            if key in overrides:
                overlay(overrides[key], specs[key], draft)
                if hashlib.sha256(overrides[key].read_bytes()).hexdigest() != new[key]["overlay"]:
                    raise ValueError(f"差异文件在安装期间发生变化 {key}")
            digest = fingerprint(draft)
            new[key]["digest"] = digest
            dest = STORE / key / digest
            if dest.resolve() != dest:
                raise ValueError(f"技能包路径异常 {key}")
            if dest.exists():
                if fingerprint(dest) != digest:
                    raise ValueError(f"已缓存目录有本地修改 {key}")
            else:
                dest.parent.mkdir(mode=0o700, exist_ok=True)
                draft.rename(dest)
        activate(previous, new, repair)
    print("已核对技能包和入口，重启宿主后检查加载情况")
