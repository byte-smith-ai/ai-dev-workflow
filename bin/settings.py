"""显式加载本地配置，绝不从当前业务仓自动加载配置。"""
from pathlib import Path
import os
import re
import tomllib

SOURCE = Path(__file__).resolve().parents[1]


def load(*paths):
    with (SOURCE / "config/default.toml").open("rb") as f:
        cfg = tomllib.load(f)
    for path in paths:
        with Path(path).expanduser().open("rb") as f:
            for section, values in tomllib.load(f).items():
                if section not in cfg or not isinstance(values, dict):
                    raise ValueError(f"未知配置段 {section}")
                for k, value in values.items():
                    if k not in cfg[section] or type(value) is not type(cfg[section][k]):
                        raise ValueError(f"配置项不存在或类型错误 {section}.{k}")
                    cfg[section][k] = value
    w, g, env = cfg["workspace"], cfg["git"], cfg["integration"]
    for name in [*w["repositories"], g["remote"], g["base_branch"], *env.values()]:
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_][\w.-]*", name) or ".." in name or name.endswith((".", ".lock")):
            raise ValueError(f"无效名称 {name!r}")
    for pattern in [g["feature_pattern"], g["hotfix_pattern"]]:
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*[_-]\{id\}[_-]\{slug\}", pattern):
            raise ValueError("分支格式应类似 dev_{id}_{slug}")
    if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", cfg["development"]["language"]):
        raise ValueError("language 应为 zh-CN 等语言代码")
    if g["base_branch"] in (env["qa_prefix"], env["dev_prefix"]):
        raise ValueError("基线和集成分支不能同名")
    if env["qa_directory"] == env["dev_directory"] or env["qa_prefix"] == env["dev_prefix"]:
        raise ValueError("集成目录和分支前缀必须能区分环境")
    if any(x not in ("codex", "antigravity", "gemini", "claude") for x in cfg["agents"]["enabled"]):
        raise ValueError("未知 AI 工具")
    if any(x < 1 for x in cfg["cleanup"].values()):
        raise ValueError("期限必须为正数")
    root = Path(w["root"]).expanduser()
    if not root.is_absolute() or not w["docs"] or not w["worktrees"] or not w["backup"]:
        raise ValueError("请指定绝对工作目录和非空路径")
    for key in ("root", "worktrees", "docs", "backup"):
        p = Path(w[key]).expanduser()
        w[key] = (root / p).resolve()
    locations = [w[key] for key in ("worktrees", "docs", "backup")]
    if any(p == q or p in q.parents or q in p.parents for i,p in enumerate(locations) for q in locations[i+1:]):
        raise ValueError("工作区、文档、备份目录须分开")
    if any(p == w["root"] or p in w["root"].parents for p in locations):
        raise ValueError("工作区、文档、备份不能包含根目录")
    return cfg


try:
    CFG = load(*filter(None, (os.environ.get("WT_PROFILE"), os.environ.get("WT_CONFIG"))))
except (OSError, ValueError, RuntimeError) as err:
    raise SystemExit(f"wt 配置错误 {err}") from None

W = CFG["workspace"]
ROOT, SHARED, DOCS, ARCHIVES = (W[k] for k in ("root", "worktrees", "docs", "backup"))
GIT, ENV, DAYS = CFG["git"], CFG["integration"], CFG["cleanup"]
REMOTE, MAIN = GIT["remote"], GIT["base_branch"]
TRACKING = f"refs/remotes/{REMOTE}"
BASE = f"{TRACKING}/{MAIN}"
INTEGRATIONS = {ENV[key + "_directory"]: ENV[key + "_prefix"] for key in ("qa", "dev")}


def topic(branch):
    return any(re.fullmatch(re.escape(GIT[key]).replace(r"\{id\}", r"\d+").replace(r"\{slug\}", r"[\w-]+"), branch)
               for key in ("feature_pattern", "hotfix_pattern"))
