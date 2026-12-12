"""独立技能包管理。基础工作流始终由 install.sh 管理。"""
import hashlib
import json
import os
from pathlib import Path

from skill_sources import REGISTRY, catalog, git, read_toml
from skill_store import HOME, HOSTS, install, issues, links, native, state

PROFILES = ("minimal", "java", "frontend", "architect", "full", "personal")


def register(parser):
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("list", help="查看各宿主目录及托管入口")
    actions.add_parser("doctor", help="检查链接、重名和文件摘要")
    rec = actions.add_parser("recommend", help="显示来源和套餐")
    rec.add_argument("--profile", choices=PROFILES)
    versions = actions.add_parser("outdated", help="核对安装记录和固定提交")
    versions.add_argument("--remote", action="store_true", help="另查上游 HEAD，不自动升级")
    export = actions.add_parser("export", help="导出可恢复的选择，不导出正文")
    export.add_argument("--to", type=Path)
    export.add_argument("--discover", action="store_true", help="也识别用户目录中的已知别名")
    for name, help_text in (("install", "新增技能入口"), ("restore", "从清单恢复"),
                            ("update", "升级指定包至当前审核版本")):
        cmd = actions.add_parser(name, help=help_text)
        cmd.add_argument("--dry-run", action="store_true", help="离线预览，不写入")
        if name == "install":
            cmd.add_argument("package", nargs="?")
            cmd.add_argument("--profile", choices=PROFILES)
        if name == "update":
            cmd.add_argument("package")
        if name != "install":
            cmd.add_argument("--from", dest="manifest", type=Path, help="显式指定 skills.toml")


def personal():
    profile = os.environ.get("WT_PROFILE")
    if profile:
        return Path(os.path.abspath(Path(profile).expanduser())).with_name("skills.toml")
    return HOME / ".config/ai-dev-workflow/skills.toml"


def read_selection(path, specs):
    raw = read_toml(path)
    selection, overrides = {}, {}
    packages = raw.get("packages")
    if not isinstance(packages, dict) or not packages or set(raw) - {"packages", "overrides", "commits"}:
        raise ValueError("需要非空 [packages]，只支持 [commits] 和 [overrides] 附加项")
    for field in ("commits", "overrides"):
        values = raw.get(field, {})
        if not isinstance(values, dict) or not set(values) <= set(packages):
            raise ValueError(f"未知包或配置错误 {field}")
    for key, names in packages.items():
        if key not in specs or not isinstance(names, list) or not names or any(not isinstance(n, str) for n in names):
            raise ValueError(f"未知包或空清单 {key}")
        spec = specs[key]
        if raw.get("commits", {}).get(key, spec["commit"]) != spec["commit"]:
            raise ValueError(f"{key} 版本锁不匹配，请使用导出时的工作流版本或重新审核")
        selected = list(spec["names"]) if names == ["*"] else names
        if not set(selected) <= set(spec["names"]):
            raise ValueError(f"清单含未登记的技能 {key}")
        selection[key] = selected
        if key in raw.get("overrides", {}):
            delta = path.parent / "overrides" / (key + ".json")
            if delta.resolve() != delta or not delta.is_file() or hashlib.sha256(delta.read_bytes()).hexdigest() != raw["overrides"][key]:
                raise ValueError(f"{key} 缺少原差异文件或摘要不符")
            overrides[key] = delta
    return selection, overrides


def entries():
    for host, root in [*HOSTS.items(), ("codex-local", ".codex/skills")]:
        base = HOME / root
        if not base.is_dir():
            continue
        for folder in sorted(base.iterdir()):
            if folder.name.startswith("."):
                continue
            if (folder / "SKILL.md").is_file() or folder.is_symlink():
                yield host, folder


def inventory(managed, specs, doctor):
    owned = links(managed)
    found = list(issues(managed))
    seen = {}
    for host, folder in entries():
        ok = (folder / "SKILL.md").is_file()
        if not ok:
            found.append(f"失效入口 {folder}")
        bucket = ("codex" if host == "codex-local" else host, folder.name)
        if bucket in seen:
            found.append(f"同名入口 {seen[bucket]} 和 {folder}")
        seen[bucket] = folder
        if not doctor:
            print(host, folder.name, "失效" if not ok else "托管" if folder in owned else "已有")
    for host, key in native(specs):
        print("宿主管理", host, key)
        if host in managed.get(key, {}).get("agents", []):
            found.append(f"{host} 重复注册 {key}")
    for key, item in managed.items():
        spec = specs.get(key)
        if not spec or item["commit"] != spec["commit"]:
            found.append(f"锁版本有变化 {key}")
        print("已登记", key, item["version"], len(item["skills"]), "项")
    print("宿主入口", len(seen), "托管入口", len(owned))
    if doctor:
        if found:
            raise ValueError("\n".join(found))
        print("已核对入口、版本和文件摘要")


def export(args, managed, specs):
    selected, pins, overrides = {}, {}, {}
    discovered = {f.name for _, f in entries() if (f / "SKILL.md").is_file()} if args.discover else set()
    if args.discover:
        for _, key in native(specs):
            discovered.update(specs[key]["names"].values())
    for key, spec in specs.items():
        record = managed.get(key, {})
        known = set(record.get("skills", []))
        if known - set(spec["names"].values()):
            raise ValueError(f"技能名称已改变，请先处理 {key}")
        names = [n for n, alias in spec["names"].items() if alias in known | discovered]
        if names:
            selected[key] = sorted(names)
            pins[key] = record.get("commit", spec["commit"])
            if "overlay" in record:
                overrides[key] = record["overlay"]
    if not selected:
        raise ValueError("没有已登记的技能包，可用 --discover 识别白名单别名")
    lines = []
    for label, values in (("packages", selected), ("commits", pins), ("overrides", overrides)):
        if values:
            lines.append(f"[{label}]")
            lines.extend(f"{key} = {json.dumps(value)}" for key, value in values.items())
    text = "\n".join(lines) + "\n"
    if args.to:
        dest = args.to.expanduser().absolute()
        if dest.resolve() != dest:
            raise ValueError("导出路径不能含链接")
        with dest.open("x") as stream:
            stream.write(text)
        print("已导出", dest)
    else:
        print(text, end="")


def run(args):
    specs, managed = catalog(), state()
    action = args.command
    if action in ("list", "doctor"):
        return inventory(managed, specs, action == "doctor")
    if action == "export":
        return export(args, managed, specs)
    if action == "outdated":
        for key, item in managed.items():
            spec = specs[key]
            print(key, item["version"], "→", spec["version"],
                  "与锁定版本一致" if item["commit"] == spec["commit"] else "可更新")
            if args.remote and "url" in spec:
                head = git(REGISTRY, "ls-remote", spec["url"], "HEAD").split()
                if not head:
                    raise ValueError(f"上游没有 HEAD {key}")
                print("上游 HEAD", head[0], "同一提交" if head[0] == spec["commit"] else "与锁定提交不同，需人工审核")
        if not managed:
            print("没有已登记的技能包")
        return
    if action == "recommend" and not args.profile:
        for key, spec in specs.items():
            print(key, spec["version"], len(spec["names"]), "项", spec.get("url", "本地通用技能"))
        for role in PROFILES[:-1]:
            selection, _ = read_selection(REGISTRY / f"profiles/{role}.toml", specs)
            print(role, sum(map(len, selection.values())), "项")
        print("personal 使用个人目录中的 skills.toml")
        return
    if action == "install" and bool(args.package) == bool(args.profile):
        raise ValueError("请指定一个包名或 --profile")
    if action == "restore":
        selection, overrides = read_selection(Path(os.path.abspath(args.manifest.expanduser())) if args.manifest else personal(), specs)
    elif action == "update":
        key = args.package
        if key not in managed or key not in specs:
            raise ValueError("仅更新已登记的包")
        spec = specs[key]
        selection = {key: [n for n, alias in spec["names"].items() if alias in managed[key]["skills"]]}
        overrides = {}
        if args.manifest or "overlay" in managed[key]:
            _, deltas = read_selection(Path(os.path.abspath(args.manifest.expanduser())) if args.manifest else personal(), specs)
            if key in deltas:
                overrides[key] = deltas[key]
    elif args.profile:
        path = personal() if args.profile == "personal" else REGISTRY / f"profiles/{args.profile}.toml"
        selection, overrides = read_selection(path, specs)
    else:
        if args.package not in specs:
            raise ValueError("包名可用 wt skills recommend 查看")
        selection, overrides = {args.package: list(specs[args.package]["names"])}, {}
    if action == "recommend":
        for key, names in selection.items():
            print(key, *[specs[key]["names"][name] for name in names])
        return
    install(selection, args.dry_run, action == "update", overrides, repair=action == "restore")
