"""按真实模块和测试文件生成最小验证计划，执行需要显式指定仓库。"""
from datetime import datetime
import hashlib
import json
from contextlib import ExitStack
import os
from pathlib import Path
import plistlib
import re
import shlex
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from settings import CFG, ENV
from workspace import SHARED, busy, exclusive_directory, git, writer
from tasks import BASE, file_changes, merge_base, task_rows


def jdk(path):
    for mise in (path / "mise.local.toml", path / "mise.toml"):
        if not mise.is_file():
            continue
        found = re.search(r'^java\s*=\s*["\'](?:[a-zA-Z-]+)?(\d+)', mise.read_text(), re.M)
        if found:
            return found[1]
    pom = path / "pom.xml"
    for _ in range(2):
        if not pom.is_file():
            return None
        project = ET.parse(pom).getroot()
        for key in ("maven.compiler.release", "java.version", "maven.compiler.source"):
            value = project.findtext("{*}properties/{*}" + key, "").strip().removeprefix("1.")
            if value.isdigit():
                return value
        parent = project.find("{*}parent")
        if parent is None:
            break
        group, artifact, version = [parent.findtext("{*}" + f, "") for f in ("groupId", "artifactId", "version")]
        if not all(re.fullmatch(r"[\w.-]+", item) and ".." not in item for item in [group, artifact, version]):
            break
        pom = Path.home() / ".m2/repository" / group.replace(".", "/") / artifact / version / f"{artifact}-{version}.pom"
    return None


def plan(path, files):
    files = [f for f in files if not f.endswith((".md", ".rst")) and not f.startswith((".idea/", ".openidea/"))]
    if not files:
        return None, ["git", "diff", "--check", BASE + "...HEAD"]
    if CFG["development"]["java"] and (path / "pom.xml").is_file():
        version = jdk(path)
        modules = {f.split("/")[0] for f in files if "/" in f and (path / f.split("/")[0] / "pom.xml").is_file()}
        names = {Path(f).stem for f in files if f.endswith(".java")}
        candidates = names | {n + suffix for n in names for suffix in ("Test", "Tests")}
        found = [Path(f) for f in git(path, "ls-files", "--cached", "--others", "--exclude-standard",
                 "--", ":(glob)**/src/test/java/**/*.java").splitlines()
                 if Path(f).stem.endswith(("Test", "Tests")) and (path / f).is_file() and Path(f).stem in candidates]
        modules.update(f.parts[0] for f in found)
        tests = sorted({f.stem for f in found})
        other = [f for f in files if f.split("/")[0] not in modules and f != ".gitignore" and not f.endswith(".sql")]
        if not version or not modules or other:
            return version, []
        if not all(re.fullmatch(r"[a-zA-Z0-9_][\w.-]*", part) for part in [*modules, *tests]):
            return version, []
        cmd = ["mvn", "-o", "-pl", ",".join(sorted(modules)), "-am"]
        if tests:
            return version, cmd + ["-Dtest=" + ",".join(tests), "-Dsurefire.failIfNoSpecifiedTests=false", "test"]
        return version, cmd + ["-DskipTests", "test-compile"]
    if CFG["development"]["frontend"] and (path / "package.json").is_file() and (path / "pnpm-lock.yaml").is_file():
        scripts = json.loads((path / "package.json").read_text()).get("scripts", {})
        tests = [f for f in files if re.search(r"\.(spec|test)\.[jt]sx?$", f) and (path / f).is_file() and not f.startswith("-")]
        if tests and "vitest" in scripts.get("test", ""):
            return None, ["pnpm", "exec", "vitest", "run", *tests]
        if "type-check" in scripts:
            return None, ["pnpm", "run", "type-check"]
    return None, []


def recommend(path, files):
    version, cmd = plan(path, files)
    if version:
        print("JDK", version)
    print("定向验证", shlex.join(cmd) if cmd else "请按仓库规则确认命令和范围")
    if cmd and cmd[-1] == "test-compile":
        print("没有精确匹配的测试，仅编译，仍需确认回归场景")
    if any(f.endswith(".sql") for f in files):
        print("SQL 单独复核，定向测试不执行迁移")
    if any(re.search(r"(?i)(-client/|/api/|/mapper/|\.sql$|pom.xml$|package.json$|lock.yaml$)", f) for f in files):
        print("复核调用方、契约、持久化兼容及交付顺序")
    return version, cmd


def java_env(version):
    env = os.environ.copy()
    if not Path("/usr/libexec/java_home").is_file():
        home = env.get("JAVA_HOME")
        if home and os.access(Path(home) / "bin/javac", os.X_OK):
            output = subprocess.check_output([str(Path(home) / "bin/javac"), "-version"], stderr=subprocess.STDOUT, text=True)
            if re.search(r"javac (?:1\.)?" + re.escape(version) + r"(?:\.|\s|$)", output):
                env["PATH"] = home + "/bin" + os.pathsep + env["PATH"]
                return env
        raise ValueError(f"请设置 JDK {version} 的 JAVA_HOME")
    # macOS 可能把没有 javac 的浏览器插件排在完整 JDK 8 之前。
    for vm in plistlib.loads(subprocess.check_output(["/usr/libexec/java_home", "-X"])):
        home = vm["JVMHomePath"]
        major = vm["JVMVersion"].removeprefix("1.").split(".")[0]
        if major == version and os.access(Path(home) / "bin/javac", os.X_OK):
            env.update(JAVA_HOME=home, PATH=home + "/bin" + os.pathsep + env["PATH"])
            return env
    raise ValueError(f"未找到包含 javac 的 JDK {version}")


def guarded_command(task, name, command):
    rows = [row for repo, row in task_rows(task) if repo.name == name]
    if len(rows) != 1 or not command:
        raise ValueError("需要唯一仓库和明确命令")
    row = rows[0]
    p = row["path"]
    if "locked" in row or busy(p) or p.parent == SHARED / ENV["qa_directory"]:
        raise ValueError("工作区不可用或属于 QA 集成目录")
    env = os.environ.copy()
    cache = None
    if Path(command[0]).name in ("mvn", "mvnw"):
        version = jdk(p)
        if not version or any(item.startswith("-Dmaven.repo.local") for item in command):
            raise ValueError("请确认 JDK 来源，勿覆盖任务隔离的 Maven 缓存")
        env = java_env(version)
        cache = Path.home() / ".cache/wt/maven" / p.relative_to(SHARED).parts[0]
        cache.mkdir(parents=True, mode=0o700, exist_ok=True)
        command = [command[0], f"-Dmaven.repo.local={cache}", *command[1:]]
    with writer(p), ExitStack() as locks:
        if cache:
            locks.enter_context(exclusive_directory(cache))
        subprocess.run(command, cwd=p, env=env, check=True)


def checkout_key(path):
    """绑定 Git 可见的版本和本地改动，不保存文件内容。"""
    digest = hashlib.sha256()
    for args in (("rev-parse", "HEAD", BASE), ("branch", "--show-current"),
                 ("diff", "--cached", "--raw", "--no-abbrev", "--no-renames", "-z", "HEAD", "--")):
        digest.update(os.fsencode(git(path, *args)) + b"\0")
    names = git(path, "ls-files", "-mz", "--others", "--exclude-standard")
    for name in sorted(set(filter(None, names.split("\0")))):
        file = path / name
        digest.update(os.fsencode(name) + b"\0")
        if not os.path.lexists(file):
            digest.update(b"deleted\0")
        elif file.is_symlink():
            digest.update(b"link:" + os.fsencode(os.readlink(file)) + b"\0")
        elif file.is_file() and file.resolve() == file:
            data = hashlib.sha256()
            with file.open("rb") as stream:
                for part in iter(lambda: stream.read(1024 * 1024), b""):
                    data.update(part)
            digest.update(str(file.stat().st_mode).encode() + b":" + data.digest())
        else:
            return None
    return digest.hexdigest()


def receipt(path):
    return Path(git(path, "rev-parse", "--absolute-git-dir")) / "wt-verify.json"


def last_check(path):
    record = receipt(path)
    if not record.exists():
        return "无执行记录"
    try:
        if record.is_symlink() or not record.is_file():
            return "验证记录异常"
        result = json.loads(record.read_text())
        label = result["label"]
        if label not in ("差异检查", "仅编译", "类型检查", "测试命令"):
            return "验证记录异常"
        when = datetime.fromisoformat(result["time"]).strftime("%Y-%m-%d %H:%M")
        if not result["key"] or result["key"] != checkout_key(path):
            return f"{when} {label}记录与当前代码不匹配，需重验"
        outcome = "成功" if result["code"] == 0 else "失败"
        return f"{when} {label}{outcome}"
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError):
        return "验证记录无法核对，需重验"


def run_check(task, name, run):
    if run and not name:
        raise ValueError("--run 需指定 --repo，并先核对脚本、测试隔离及外部依赖")
    rows = [(r, x) for r, x in task_rows(task) if not name or name == r.name]
    if not rows or (run and len(rows) != 1):
        raise ValueError("目标仓库不存在或不唯一")
    for repo, row in rows:
        p = row["path"]
        print(repo.name, p)
        base = merge_base(p, row["HEAD"])
        version, cmd = recommend(p, file_changes(p, base))
        if not run:
            continue
        if not cmd or "locked" in row or busy(p) or git(p, "rev-parse", "HEAD") != row["HEAD"]:
            raise ValueError("没有明确验证命令或工作区不可用")
        env = java_env(version) if version else os.environ.copy()
        if version:
            subprocess.run(["mvn", "-version"], cwd=p, env=env, check=True)
        if cmd[0] == "pnpm" and (not (p / "node_modules").is_dir() or (p / "node_modules").is_symlink()):
            raise ValueError("需在目标仓库按锁文件安装依赖，不复用其他工作区的 node_modules")
        with writer(p):
            key = checkout_key(p)
            if git(p, "rev-parse", "HEAD") != row["HEAD"]:
                raise ValueError("验证前 HEAD 变化，请重新核对")
            label = {"git": "差异检查"}.get(cmd[0]) or {
                "test-compile": "仅编译", "type-check": "类型检查"
            }.get(cmd[-1], "测试命令")
            target = receipt(p)
            code = None
            try:
                for args in ([["git", "diff", "--check", "HEAD"]] if cmd[0] == "git" else []) + [cmd]:
                    subprocess.run(args, cwd=p, env=env, check=True)
                code = 0
            except subprocess.CalledProcessError as error:
                code = error.returncode
                raise
            finally:
                with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False) as tmp:
                    json.dump(dict(key=key, label=label, time=datetime.now().isoformat(), code=code), tmp)
                os.replace(tmp.name, target)
