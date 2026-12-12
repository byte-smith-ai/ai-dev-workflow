"""创建独立的文件快照，恢复时不写入原工作区。"""
from datetime import datetime
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

from tasks import ARCHIVES, task_rows
from workspace import SHARED, busy, git, location, writer


def safe(name):
    path = Path(name)
    if not path.parts or path.is_absolute() or any(p.casefold() in ("..", ".git") for p in path.parts):
        raise ValueError(f"不安全的归档路径 {name!r}")
    return path


def files(p):
    names = git(p, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    names += git(p, "ls-files", "-z", "-oi", "--exclude-standard", "--", ":(glob)**/AGENTS.md", ":(glob)**/CLAUDE.md").split("\0")
    for name in sorted(set(filter(None, names))):
        f = p / safe(name)
        if not os.path.lexists(f):
            continue
        if f.resolve() != f or not f.is_file():
            raise ValueError(f"需人工处理链接、子模块或特殊文件 {f}")
        yield f


def archive(task):
    rows = task_rows(task)
    group = rows[0][1]["path"].relative_to(SHARED).parts[0]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    ARCHIVES.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = ARCHIVES / f"{group}--{stamp}.zip"
    with ExitStack() as locks, tempfile.TemporaryDirectory(dir=ARCHIVES) as tmp:
        for _, row in rows:
            locks.enter_context(writer(row["path"]))
        draft = Path(tmp) / "archive"
        metadata = {}
        with zipfile.ZipFile(draft, "x", zipfile.ZIP_DEFLATED, compresslevel=2) as z:
            for _, row in rows:
                p = row["path"]
                if busy(p) or "locked" in row or git(p, "ls-files", "-u"):
                    raise ValueError(f"存在锁或未完成操作 {p}")
                head = row["HEAD"]
                prefix = location(row)
                metadata[prefix] = {"HEAD": head, "branch": row["branch"]}
                patch = subprocess.check_output(["git", "-C", p, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", head])
                if patch:
                    z.writestr(f"_index/{prefix}.patch", patch)
                for f in files(p):
                    z.write(f, str(f.relative_to(SHARED)))
                if git(p, "rev-parse", "HEAD") != head:
                    raise ValueError(f"归档中 HEAD 改变 {p}")
            z.writestr("_worktrees.json", json.dumps(metadata, ensure_ascii=False, indent=2))
        draft.chmod(0o600)
        with zipfile.ZipFile(draft) as z:
            if z.testzip() is not None:
                raise ValueError("归档校验失败")
            for _, row in rows:
                p = row["path"]
                saved = {n for n in z.namelist() if n.startswith(location(row) + "/")}
                current = {str(f.relative_to(SHARED)) for f in files(p)}
                if git(p, "rev-parse", "HEAD") != row["HEAD"] or saved != current or any(z.read(n) != (SHARED / n).read_bytes() for n in saved):
                    raise ValueError(f"文件集合或内容改变 {p}")
        os.link(draft, dest)
    print(dest)


def restore(task, target):
    if not re.fullmatch(r"[\w.-]+", task) or task in {".", ".."}:
        raise ValueError("请指定编号、任务目录或归档文件名")
    matches = [p for p in ARCHIVES.glob("*.zip") if task in (p.name, p.name.split("--")[0])
               or task.isdigit() and task in re.split("[-_]", p.name.split("--")[0])]
    legacy = [p for p in ARCHIVES.glob("*/*.tar.gz") if p.name == task or
              (task.isdigit() and task in re.split("[-_]", p.name) and p.name.startswith("code--worktrees--"))]
    if len(matches) > 1 or (not matches and len({f.parent for f in legacy}) > 1):
        raise ValueError("有多份快照，请指定文件名 " + ", ".join(f.name for f in matches or legacy))
    if not matches and not legacy:
        raise ValueError("没有匹配的快照")
    dest = target or ARCHIVES / "restored" / (task + "-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    dest = dest.expanduser().absolute()
    if dest.resolve() != dest or os.path.lexists(dest):
        raise ValueError(f"目标已存在或包含链接 {dest}")
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp) / "files"
        out.mkdir(mode=0o700)

        def unpack(name, stream, mode):
            f = out / safe(name)
            f.parent.mkdir(parents=True, exist_ok=True)
            with stream, f.open("xb") as handle:
                shutil.copyfileobj(stream, handle)
            f.chmod(0o700 if mode & 0o111 else 0o600)

        if matches:
            with zipfile.ZipFile(matches[0]) as z:
                for item in z.infolist():
                    if not item.is_dir():
                        unpack(item.filename, z.open(item), item.external_attr >> 16)
        else:
            for src in legacy:
                with tarfile.open(src, "r:gz") as t:
                    for item in t:
                        if item.isdir() or ".git" in Path(item.name).parts:
                            continue
                        if not item.isfile():
                            raise ValueError(f"旧快照包含链接或特殊文件 {item.name}")
                        unpack(item.name, t.extractfile(item), item.mode)
        if not any(out.iterdir()):
            raise ValueError("快照未包含可恢复文件")
        dest.mkdir(mode=0o700)
        for child in out.iterdir():
            child.rename(dest / child.name)
    print("已恢复独立文件副本", dest)
