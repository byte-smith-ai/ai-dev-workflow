"""用本机清单管理安装文件。冲突发生在写入前，升级可从上一份清单回滚。"""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.pop("WT_CONFIG", None)
os.environ.pop("WT_PROFILE", None)
from settings import SOURCE, load
from skill_store import HOSTS

HOME = Path.home().resolve()
STATE = HOME / ".local/share/ai-dev-workflow"
RUNTIME = STATE / "runtime"
CURRENT = STATE / "installed.json"
PREVIOUS = STATE / "previous.json"
CLI = HOME / ".local/bin/wt"
ENTRIES = {"codex": ".codex/AGENTS.md", "antigravity": ".gemini/config/AGENTS.md",
           "gemini": ".gemini/GEMINI.md", "claude": ".claude/CLAUDE.md"}


def read(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"拒绝读取链接或非普通文件 {path}")
    return path.read_text(encoding="utf-8")


def manifest(profile, config):
    paths = []
    if profile:
        paths.append(Path(profile) / "profile.toml")
    if config:
        paths.append(Path(config))
    cfg = load(*paths)
    w, agents = cfg["workspace"], cfg["agents"]
    root, docs = w["root"], w["docs"]
    files = {}

    def add(path, content):
        if str(path) in files and content != files[str(path)]:
            raise ValueError(f"多个模块争用同一路径 {path}")
        files[str(path)] = content

    for folder, pattern in [("bin", "*.py"), ("bin", "wt"), ("config", "default.toml"),
                            ("config", "permissions.toml"), ("workflows", "*.md"),
                            ("standards", "*.md"), ("agents/shared", "*.md")]:
        for src in sorted((SOURCE / folder).glob(pattern)):
            if src.name != "setup_workspace.py":
                add(RUNTIME / src.relative_to(SOURCE), read(src))
    for pattern in ("*.toml", "profiles/*.toml", "builtin/*/SKILL.md"):
        for src in sorted((SOURCE / "skill-registry").glob(pattern)):
            add(RUNTIME / src.relative_to(SOURCE), read(src))
    if profile and (Path(profile) / "skills.toml").is_file():
        from skills import read_selection, catalog
        selection = Path(profile) / "skills.toml"
        _, overrides = read_selection(selection, catalog())
        add(RUNTIME / "skills.toml", read(selection))
        for src in overrides.values():
            add(RUNTIME / "overrides" / src.name, read(src))
    quote = lambda p: shlex.quote(str(p))
    launch = "#!/bin/sh\nset -eu\n"
    for name, src in (("WT_PROFILE", Path(profile) / "profile.toml" if profile else None),
                      ("WT_CONFIG", Path(config) if config else None)):
        if src:
            dest = RUNTIME / (name.lower() + ".toml")
            add(dest, read(src))
            launch += f'if [ -z "${{{name}:-}}" ]; then export {name}={quote(dest)}; fi\n'
    launch += f'exec {quote(sys.executable)} -IB {quote(RUNTIME / "bin/wt")} "$@"\n'
    add(CLI, launch)
    if agents["enabled"]:
        shared = read(SOURCE / "agents/shared/AGENTS.md")
        prefs = Path(profile) / "preferences.md" if profile else None
        if prefs and prefs.exists():
            shared += "\n" + read(prefs)
        add(root / "AGENTS.md", shared.replace("{{RUNTIME}}", str(RUNTIME)) + "\n默认语言 " + cfg["development"]["language"] + "\n")
        for name in agents["enabled"]:
            entry, skills = ENTRIES[name], HOSTS[name]
            if agents["global_rules"]:
                add(HOME / entry, read(SOURCE / f"agents/{name}/entry.md").replace("{{ROOT}}", str(root)))
            if agents["skills"]:
                for src in (SOURCE / "skills").glob("*/SKILL.md"):
                    add(HOME / skills / src.parent.name / "SKILL.md", read(src))
    if cfg["modules"]["templates"]:
        for src in (SOURCE / "templates/requirement").glob("*.md"):
            add(docs / "templates/requirement" / src.name, read(src))
    if cfg["modules"]["automation"]:
        for src in (SOURCE / "automation").glob("*.md"):
            add(RUNTIME / "automation" / src.name, read(src))
    dirs = [root, docs, *(w["worktrees"] / cfg["integration"][key+"_directory"] for key in ("qa", "dev"))]
    return dict(files=files, dirs=list(map(str, dirs)), profile=profile, config=config)


def put(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).chmod(0o700 if path == CLI else 0o600)
    os.replace(tmp.name, path)


def choose():
    print("回车沿用默认值。基础 Git 和 wt 始终安装。")
    agents = input("工具名用逗号分隔 [codex,antigravity]，仅 CLI 输入 none > ").strip() or "codex,antigravity"
    enabled = [] if agents == "none" else [n.strip() for n in agents.split(",")]
    if not set(enabled) <= ENTRIES.keys():
        raise ValueError("可选工具 " + ", ".join(ENTRIES))
    def ask(module):
        return "false" if input(f"启用 {module} [Y/n] > ").lower() in ("n", "no") else "true"
    lines = ["[agents]", "enabled = " + json.dumps(enabled)]
    if enabled:
        lines += ["skills = " + ask("Skills"), "global_rules = " + ask("全局入口")]
    lines += ["[modules]", "templates = " + ask("需求模板"), "automation = " + ask("巡检模板"),
              "[development]", "java = " + ask("Java 验证"), "frontend = " + ask("前端验证")]
    path = HOME / ".config/ai-dev-workflow/selection.toml"
    if path.resolve() != path or os.path.lexists(path):
        raise ValueError(f"已有配置或链接，请检查 {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        stream.write("\n".join(lines) + "\n")
    print(f"已保存 {path}，后续更新复用。")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("update", "uninstall", "rollback", "check"):
        mode.add_argument("--" + name, action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--profile", type=Path, help="包含 profile.toml 的个人配置目录")
    parser.add_argument("--config", type=Path, help="项目覆盖 TOML")
    parser.add_argument("--choose", action="store_true", help="首次安装时选择模块并生成配置")
    args = parser.parse_args()
    empty = dict(files={}, dirs=[])
    old = json.loads(read(CURRENT)) if os.path.lexists(CURRENT) else empty
    if args.choose:
        if old["files"] or any([args.dry_run, args.config, args.check, args.rollback, args.update, args.uninstall]):
            raise ValueError("--choose 仅用于首次安装，已有选择请改用 --config")
        args.config = choose()
    if not old["files"] and (args.update or args.uninstall or args.check):
        raise ValueError("未安装，请先执行 ./install.sh")
    if args.rollback:
        new = json.loads(read(PREVIOUS))
    elif args.uninstall:
        new = empty
    else:
        profile = str(args.profile.expanduser().resolve()) if args.profile else old.get("profile")
        config = str(args.config.expanduser().resolve()) if args.config else old.get("config")
        new = manifest(profile, config)
    paths = sorted(set(old["files"]) | set(new["files"]))
    edits, conflicts = [], []
    for directory in map(Path, new["dirs"]):
        if directory.resolve() != directory or (directory.exists() and not directory.is_dir()):
            conflicts.append(directory)
    for key in paths:
        path = Path(key)
        before, after = old["files"].get(key), new["files"].get(key)
        if not path.is_absolute() or path.resolve() != path or path in (CURRENT, PREVIOUS):
            conflicts.append(path)
            continue
        if os.path.lexists(path):
            if before is None or not path.is_file() or read(path) != before:
                conflicts.append(path)
                continue
        else:
            before = None
        if before != after or (path == CLI and after is not None and not os.access(path, os.X_OK)):
            edits.append((path, before, after))
            print("移除" if after is None else "新增" if before is None else "更新", path)
    if conflicts:
        raise ValueError("保留现状，未写入。冲突路径\n" + "\n".join(map(str, conflicts)))
    missing = [d for d in map(Path, new["dirs"]) if not d.is_dir()]
    if not edits and not missing and old == new:
        print("配置一致，无需更新")
        return
    if args.check:
        raise ValueError("安装和当前来源不一致")
    if args.dry_run:
        print("预览完成，未写入")
        return
    if old["files"] and not args.update and not args.rollback and not args.uninstall:
        raise ValueError("已有安装，请使用 ./update.sh")
    if STATE.resolve() != STATE:
        raise ValueError("状态目录路径含链接")
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    history = json.dumps(old, ensure_ascii=False)
    if old["files"] or args.rollback:
        put(PREVIOUS, history)
    done = []
    try:
        for d in missing:
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
        for path, before, after in edits:
            if path.resolve() != path or (os.path.lexists(path) and (before is None or read(path) != before)):
                raise ValueError(f"执行期间文件变化 {path}")
            if after is None:
                path.unlink()
            else:
                put(path, after)
            done.append((path, before))
        put(CURRENT, json.dumps(new, ensure_ascii=False))
    except BaseException:
        for path, before in reversed(done):
            if before is None:
                path.unlink(missing_ok=True)
            else:
                put(path, before)
        raise
    print("已卸载，保留工作区和上次安装备份" if args.uninstall else f"已应用 {len(edits)} 项变更。命令入口 {CLI}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as err:
        sys.exit(f"setup: {err}")
