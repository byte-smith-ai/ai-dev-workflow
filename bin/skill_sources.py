"""读取白名单、取固定 Git 对象、构造不执行代码的技能副本。"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib

from settings import SOURCE

REGISTRY = SOURCE / "skill-registry"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHA = re.compile("[0-9a-f]{40}")


def read_toml(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"缺少配置或路径含链接 {path}")
    with path.open("rb") as stream:
        return tomllib.load(stream)


def catalog():
    sources = read_toml(REGISTRY / "sources.toml")
    versions = read_toml(REGISTRY / "versions.lock.toml")
    aliases = read_toml(REGISTRY / "aliases.toml")
    if sources.keys() != versions.keys() or sources.keys() != aliases.keys():
        raise ValueError("来源、别名和版本锁的包名不一致")
    seen = set()
    for key, spec in sources.items():
        spec.update(versions[key])
        if not NAME.fullmatch(key) or not re.fullmatch(r"[\w-]+/[\w-]+", spec["repository"], re.ASCII):
            raise ValueError("不支持的包或 GitHub 仓库名称")
        if not SHA.fullmatch(spec["commit"]) or spec["license"] != "MIT":
            raise ValueError(f"需要完整提交和已审核的 MIT 许可 {key}")
        names = {}
        for name in spec["skills"]:
            alias = aliases[key]["prefix"] + name
            if not NAME.fullmatch(name) or not NAME.fullmatch(alias) or len(alias) > 64 or alias in seen:
                raise ValueError(f"名称冲突或无效 {alias}")
            seen.add(alias)
            names[name] = alias
        spec["names"] = names
        spec["url"] = "https://github.com/" + spec["repository"] + ".git"
    builtin = REGISTRY / "builtin"
    names = {p.parent.name: p.parent.name for p in sorted(builtin.glob("*/SKILL.md"))}
    if not names or seen.intersection(names) or any(not NAME.fullmatch(n) for n in names):
        raise ValueError("通用技能缺失或与上游重名")
    sources["builtin"] = dict(names=names, version="bundled", commit=fingerprint(builtin))
    return sources


def git(folder, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(folder), *args],
        env=env, timeout=120, stderr=subprocess.PIPE).decode().strip()


def fetch(folder, spec):
    git(folder, "init", "-q", "--bare", "--template=")
    git(folder, "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", spec["url"], spec["commit"])
    if git(folder, "rev-parse", "--verify", "FETCH_HEAD^{commit}") != spec["commit"]:
        raise ValueError("远端提交与锁文件不符")
    archive = folder / "source.tar"
    git(folder, "archive", "--format=tar", "--output=" + str(archive), spec["commit"])
    return archive


def extract(archive, dest):
    total = 0
    with tarfile.open(archive, "r:") as stream:
        for entry in stream:
            path = Path(entry.name)
            if not path.parts or path.parts[0] not in {"LICENSE", "README.md", "mirror-assets", "skills", "docs", "references", "agents", "scripts"}:
                continue
            if path.is_absolute() or any(p.casefold() in ("..", ".git") for p in path.parts):
                raise ValueError(f"无效上游路径 {path}")
            if entry.isdir():
                continue
            total += entry.size
            if not entry.isfile() or total > 32 * 1024 * 1024:
                raise ValueError(f"仅允许普通文件，包上限 32 MiB {path}")
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(entry) as src, target.open("xb") as out:
                out.write(src.read())
            target.chmod(0o700 if entry.mode & 0o111 else 0o600)
    if not (dest / "LICENSE").is_file() or "MIT License" not in (dest / "LICENSE").read_text():
        raise ValueError("缺少预期的许可证")


def namespace(dest, names):
    root = dest / "skills"
    if set(names) != {p.parent.name for p in root.glob("*/SKILL.md")}:
        raise ValueError("技能目录与登记清单不同，请审核上游版本")
    # 仅替换技能调用和技能目录，不改变普通文本、命令参数或外部 URL。
    calls = re.compile(r"https?://[^\s>)\]]+|(?P<lead>\.\./|skills/|(?<![\w.:/-])[/\x24])(?P<skill>"
                       + "|".join(map(re.escape, names)) + r")(?![\w-])")
    for file in dest.rglob("*.md"):
        text = file.read_text()
        if file.name == "SKILL.md" and file.parent.parent == root:
            name = file.parent.name
            if not text.startswith(f"---\nname: {name}\n"):
                raise ValueError(f"上游技能名与目录不一致 {name}")
            text = text.replace(f"name: {name}\n", f"name: {names[name]}\n", 1)
        if any(a != b for a, b in names.items()):
            text = calls.sub(lambda m: m["lead"] + names[m["skill"]] if m["skill"] else m[0], text)
        file.write_text(text)
    for name, alias in names.items():
        if name != alias:
            (root / name).rename(root / alias)


def build(spec, dest):
    if "url" not in spec:
        for name in spec["names"]:
            source = REGISTRY / "builtin" / name / "SKILL.md"
            entry = dest / "skills" / name / "SKILL.md"
            entry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            data = source.read_text()
            if not data.startswith(f"---\nname: {name}\n"):
                raise ValueError(f"通用技能名称错误 {name}")
            entry.write_text(data)
        return
    with tempfile.TemporaryDirectory() as tmp:
        extract(fetch(Path(tmp).resolve(), spec), dest)
    namespace(dest, spec["names"])
    (dest / "origin.json").write_text(json.dumps({k: spec[k] for k in ("repository", "commit", "version")}, indent=2))


def fingerprint(folder):
    digest = hashlib.sha256()
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError(f"包目录无效 {folder}")
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"不受支持的文件 {path}")
        if path.is_file():
            digest.update(os.fsencode(path.relative_to(folder)) + b"\0")
            digest.update(bytes([bool(path.stat().st_mode & 0o111)]))
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def overlay(path, spec, dest):
    """只接受锁定版本对应的行差异，且仅限包内的说明与宿主元数据。"""
    data = json.loads(path.read_text())
    if data["commit"] != spec["commit"]:
        raise ValueError(f"个人差异针对另一版本，请重新审查 {path.name}")
    for name, change in data["files"].items():
        rel = Path(name)
        parts = rel.parts
        if (not parts or rel.is_absolute() or any(part.startswith(".") for part in parts)
                or not (len(parts) >= 3 and parts[0] == "skills" and parts[1] in spec["names"].values()
                        or name == "references/definition-of-done.md")
                or not (rel.suffix == ".md" or parts[-2:] == ("agents", "openai.yaml"))):
            raise ValueError(f"拒绝非技能文档路径 {name}")
        file = dest / rel
        if file.resolve() != file:
            raise ValueError(f"拒绝写入链接 {name}")
        before = file.read_text() if file.exists() else ""
        if hashlib.sha256(before.encode()).hexdigest() != change["before"]:
            raise ValueError(f"个人差异基线不一致 {name}")
        lines = before.splitlines(keepends=True)
        last = len(lines)
        for start, end, replacement in reversed(change["edits"]):
            if not 0 <= start <= end <= last or not isinstance(replacement, str):
                raise ValueError(f"行范围异常 {name}")
            lines[start:end] = [replacement]
            last = start
        result = "".join(lines)
        if file.name == "SKILL.md" and not result.startswith(f"---\nname: {parts[1]}\n"):
            raise ValueError(f"差异改变了技能身份 {name}")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(result)
