"""Files and folders, without clicking. Everything can be undone, and deleting goes to the Recycle Bin."""
import fnmatch
import os
import re
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .. import config, undo
from ..safety import Risk
from . import ToolError, tool

TEXT = {"type": "string"}
PATHS = {"type": "array", "items": TEXT, "description": "Full paths."}
SYSTEM = [Path(os.environ.get(v, d)) for v, d in (
    ("SystemRoot", r"C:\Windows"), ("ProgramFiles", r"C:\Program Files"),
    ("ProgramFiles(x86)", r"C:\Program Files (x86)"), ("ProgramData", r"C:\ProgramData"))]
SECRETS = re.compile(r"(^|[\\/])(\.ssh|\.aws|\.gnupg|\.env[^\\/]*|id_rsa[^\\/]*|[^\\/]*\.(pem|pfx|kdbx|key)|login data|"
                     r"cookies|credentials[^\\/]*)([\\/]|$)", re.I)
PROGRAMS = re.compile(r"\.(exe|msi|bat|cmd|ps1|vbs|js|jse|wsf|reg|scr|lnk|com|hta)$", re.I)
SKIP = {"node_modules", ".git", "__pycache__", "appdata", "$recycle.bin", ".venv", "venv"}


def inside(path: Path, folder: Path) -> bool:
    try:
        return path.resolve().is_relative_to(folder.resolve())
    except OSError:
        return False


def clean(value) -> Path:
    path = Path(os.path.expandvars(os.path.expanduser(str(value or "").strip().strip('"'))))
    if not path.is_absolute():
        raise ToolError(f"Use a full path, such as {config.Path.home() / 'Documents' / 'file.txt'}.")
    if str(path).startswith("\\\\"):
        raise ToolError("Network folders are not supported.")
    return Path(os.path.abspath(path))


def readable(value) -> Path:
    path = clean(value)
    if inside(path, config.DATA):
        raise ToolError("Lucky AI's own private folder is not available.")
    if not path.exists():
        raise ToolError(f"{path} does not exist.")
    return path


def writable(job, value) -> Path:
    path = clean(value)
    if any(inside(path, folder) for folder in SYSTEM) or len(path.parts) < 2:
        raise ToolError("Windows and program folders are never changed.")
    if inside(path, config.DATA):
        raise ToolError("Lucky AI's own private folder is not available.")
    if job.list and job.list.path and path == job.list.path or inside(path, config.tasks_folder()):
        raise ToolError("The checklist folder belongs to the checker. Save somewhere else.")
    job.agent.lock_file(job, str(path))
    return path


def touch(job, *paths) -> None:
    job.touched += [str(p) for p in paths]


def secret_risk(paths, app="files") -> Risk | None:
    found = [str(p) for p in paths if SECRETS.search(str(p))]
    return Risk("secret", f"Read a file that may hold passwords or keys: {found[0]}", app, serious=True) if found else None


def write_risk(job, path, new_content=True) -> Risk | None:
    path = clean(path)
    if PROGRAMS.search(path.name) or "startup" in str(path.parent).lower():
        return Risk("install", f"Create a file that can run as a program: {path}", "files", serious=True)
    if path.exists() and new_content and str(path).lower() not in {t.lower() for t in getattr(job, "made", [])}:
        return Risk("overwrite", f"Change the existing file {path}", "files")
    return None


@tool("list_folder", "List the files and folders in a folder, newest first, with sizes and dates.",
      {"path": TEXT}, reads_outside=True)
def list_folder(job, a):
    path = readable(a["path"])
    if not path.is_dir():
        raise ToolError("That is a file, not a folder.")
    items = []
    for item in path.iterdir():
        try:
            info = item.stat()
            items.append((info.st_mtime, f"{item.name}{chr(92) if item.is_dir() else ''} | "
                                         f"{'' if item.is_dir() else f'{info.st_size} bytes | '}"
                                         f"{datetime.fromtimestamp(info.st_mtime):%Y-%m-%d %H:%M}"))
        except OSError:
            continue
    items.sort(reverse=True)
    return {"folder": str(path), "count": len(items), "items": [t for _, t in items[:300]]}


@tool("find_files", "Find files by name, with * and ?, in a folder and everything below it.",
      {"folder": TEXT, "name": {"type": "string", "description": "Such as *invoice*.pdf"}}, reads_outside=True)
def find_files(job, a):
    root, pattern = readable(a["folder"]), str(a["name"]).lower()
    if "*" not in pattern and "?" not in pattern:
        pattern = f"*{pattern}*"
    found, end, complete = [], time.monotonic() + 20, True
    for folder, folders, names in os.walk(root):
        job.rest()
        folders[:] = [f for f in folders if f.lower() not in SKIP]
        if inside(Path(folder), config.DATA):
            folders[:] = []
            continue
        for name in names:
            if fnmatch.fnmatch(name.lower(), pattern):
                path = Path(folder) / name
                try:
                    info = path.stat()
                    found.append((info.st_mtime, f"{path} | {info.st_size} bytes | "
                                                 f"{datetime.fromtimestamp(info.st_mtime):%Y-%m-%d %H:%M}"))
                except OSError:
                    continue
        if time.monotonic() > end or len(found) > 2000:
            complete = False
            break
    found.sort(reverse=True)
    return {"count": len(found), "newest_first": [t for _, t in found[:150]], "searched_everything": complete}


@tool("write_file", "Create or replace a text file, such as txt, md, csv, html or code.",
      {"path": TEXT, "text": TEXT}, risk=lambda job, a: write_risk(job, a["path"]))
def write_file(job, a):
    path = writable(job, a["path"])
    if path.suffix.lower() in (".docx", ".xlsx", ".pptx", ".pdf", ".doc", ".xls"):
        raise ToolError("This tool only writes plain text. Use the Word, Excel or PowerPoint tool.")
    undo.before_change(job.id, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".lucky.tmp")
    encoding = "utf-8-sig" if path.suffix.lower() == ".csv" else "utf-8"  # Excel needs the mark to show é
    try:
        temp.write_text(str(a["text"]), encoding=encoding)
        temp.replace(path)  # never half a file
    finally:
        temp.unlink(missing_ok=True)
    job.made = [*getattr(job, "made", []), str(path)]
    touch(job, path)
    return {"saved": str(path), "characters": len(str(a["text"]))}


@tool("edit_file", "Replace exact text inside an existing plain text or code file without rewriting the whole file.",
      {"path": TEXT, "find": TEXT, "replace": TEXT,
       "all": {"type": "boolean", "description": "Replace every occurrence (default: only the first)."}},
      ["path", "find", "replace"], risk=lambda job, a: write_risk(job, a["path"]))
def edit_file(job, a):
    path = writable(job, readable(a["path"]))
    if path.suffix.lower() in (".docx", ".xlsx", ".pptx", ".pdf", ".doc", ".xls"):
        raise ToolError("This tool only edits plain text. Use the Word, Excel or PowerPoint tool.")
    find = str(a["find"])
    if not find:
        raise ToolError("find cannot be empty.")
    encoding = "utf-8-sig" if path.suffix.lower() == ".csv" else "utf-8"
    original = path.read_text(encoding=encoding)
    count = original.count(find)
    if count == 0:
        raise ToolError("The exact text to replace was not found in the file.")
    updated = original.replace(find, str(a["replace"])) if a.get("all") else original.replace(find, str(a["replace"]), 1)
    undo.before_change(job.id, path)
    temp = path.with_name(path.name + ".lucky.tmp")
    try:
        temp.write_text(updated, encoding=encoding)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    job.made = [*getattr(job, "made", []), str(path)]
    touch(job, path)
    return {"saved": str(path), "replaced": count if a.get("all") else 1}


@tool("search_in_files", "Search for text inside plain text and code files in a folder and its subfolders.",
      {"folder": TEXT, "query": TEXT, "pattern": {"type": "string", "description": "Optional filename pattern such as *.py or *.txt."}},
      ["folder", "query"], reads_outside=True)
def search_in_files(job, a):
    root = readable(a["folder"])
    if not root.is_dir():
        raise ToolError("That is a file, not a folder.")
    query = str(a["query"]).strip()
    if not query:
        raise ToolError("query cannot be empty.")
    needle = query.lower()
    glob = str(a.get("pattern") or "*").lower()
    matches, end, complete = [], time.monotonic() + 20, True
    for folder, folders, names in os.walk(root):
        job.rest()
        folders[:] = [f for f in folders if f.lower() not in SKIP]
        if inside(Path(folder), config.DATA):
            folders[:] = []
            continue
        for name in names:
            if not fnmatch.fnmatch(name.lower(), glob):
                continue
            path = Path(folder) / name
            if SECRETS.search(str(path)):
                continue
            try:
                if path.stat().st_size > 2_000_000:
                    continue
                raw = path.read_bytes()
                if b"\0" in raw[:2000]:
                    continue
                text = raw.decode("utf-8", errors="ignore")
            except OSError:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    matches.append(f"{path}:{lineno}: {line.strip()[:200]}")
                    if len(matches) >= 120:
                        complete = False
                        break
            if not complete or time.monotonic() > end:
                complete = False
                break
        if not complete:
            break
    return {"count": len(matches), "matches": matches, "searched_everything": complete}


@tool("make_folder", "Create a folder.", {"path": TEXT})
def make_folder(job, a):
    path = writable(job, a["path"])
    if not path.exists():
        undo.before_change(job.id, path)
        path.mkdir(parents=True)
    touch(job, path)
    return {"folder": str(path)}


def _pairs(a) -> list[tuple[Path, Path]]:
    pairs = []
    for item in a.get("items") or []:
        old, new = readable(item["from"]), clean(item["to"])
        if new.is_dir() and not (old.is_dir() and old.parent == new.parent):
            new = new / old.name
        pairs.append((old, new))
    if not pairs:
        raise ToolError("items is empty.")
    return pairs


def _move_risk(job, a):
    pairs = _pairs(a)
    if hit := next((new for old, new in pairs if new.exists() and old != new), None):
        return Risk("overwrite", f"Replace the existing file {hit}", "files")
    if any(PROGRAMS.search(new.name) and not PROGRAMS.search(old.name) or "startup" in str(new.parent).lower()
           for old, new in pairs):
        return Risk("install", "Place a program where it can run", "files", serious=True)
    if len(pairs) > 30:
        return Risk("move", f"Move or copy {len(pairs)} files", "files")
    return secret_risk([p for p, _ in pairs])


ITEMS = {"items": {"type": "array", "items": {"type": "object", "properties": {"from": TEXT, "to": TEXT},
                                              "required": ["from", "to"]},
                   "description": "Full paths. 'to' is the new path, or an existing folder."}}


@tool("move_files", "Move or rename files and folders. Give all of them in one call.", ITEMS, risk=_move_risk)
def move_files(job, a):
    done = []
    for old, new in _pairs(a):
        job.rest()
        writable(job, old), writable(job, new)
        if new.exists() and str(old).lower() != str(new).lower():
            undo.before_delete(job.id, new)
            undo.recycle(new)
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
        undo.after_move(job.id, old, new)
        done.append(str(new))
        touch(job, new)
    return {"moved": len(done), "now_at": done[:60]}


@tool("copy_files", "Copy files and folders. Give all of them in one call.", ITEMS, risk=_move_risk)
def copy_files(job, a):
    done = []
    for old, new in _pairs(a):
        job.rest()
        writable(job, new)
        if old == new:
            raise ToolError("The copy needs another name or folder.")
        undo.before_change(job.id, new)
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(old, new, dirs_exist_ok=True) if old.is_dir() else shutil.copy2(old, new)
        done.append(str(new))
        touch(job, new)
    return {"copied": len(done), "now_at": done[:60]}


def _delete_risk(job, a):
    paths = [clean(p) for p in a.get("paths") or []]
    first = ", ".join(p.name for p in paths[:3])
    return Risk("delete", f"Move {len(paths)} item{'s' if len(paths) != 1 else ''} to the Recycle Bin: {first}"
                          f"{'…' if len(paths) > 3 else ''}", "files")


@tool("delete_files", "Move files and folders to the Recycle Bin.", {"paths": PATHS}, risk=_delete_risk)
def delete_files(job, a):
    paths = [writable(job, readable(p)) for p in a.get("paths") or []]
    for path in paths:
        if path == Path.home() or path.parent == Path.home() or len(path.parts) < 3:
            raise ToolError(f"{path} is a main folder and is never deleted.")
    for path in paths:
        job.rest()
        undo.before_delete(job.id, path)
        undo.recycle(path)
        touch(job, path)
    return {"in_recycle_bin": [str(p) for p in paths]}


@tool("zip_files", "Put files and folders in one new zip file.", {"paths": PATHS, "to": TEXT},
      risk=lambda job, a: secret_risk(a.get("paths") or []) or write_risk(job, a["to"]))
def zip_files(job, a):
    target, sources = writable(job, a["to"]), [readable(p) for p in a.get("paths") or []]
    if target.suffix.lower() != ".zip" or not sources:
        raise ToolError("Give at least one path, and a name that ends in .zip.")
    undo.before_change(job.id, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp, count = target.with_name(target.name + ".lucky.tmp"), 0
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
            for source in sources:
                for file in ([source] if source.is_file() else [f for f in source.rglob("*") if f.is_file()]):
                    if file not in (temp, target):
                        job.check()
                        z.write(file, file.relative_to(source.parent))
                        count += 1
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    touch(job, target)
    return {"zip": str(target), "files": count}


@tool("unzip_file", "Unpack a zip file into a folder.", {"path": TEXT, "to": TEXT})
def unzip_file(job, a):
    source, target = readable(a["path"]), writable(job, a["to"])
    with zipfile.ZipFile(source) as z:
        items = z.infolist()
        if len(items) > 20_000 or sum(i.file_size for i in items) > 2 * 1024 ** 3:
            raise ToolError("This zip file is too large to unpack safely.")
        for item in items:
            if not inside(target / item.filename, target):
                raise ToolError("This zip file tries to write outside its folder, so it was not unpacked.")
            if (target / item.filename).is_file():
                raise ToolError(f"{item.filename} already exists there. Use a new folder.")
        new = not target.exists()
        if new:
            undo.before_change(job.id, target)
        else:
            for item in items:
                if not item.is_dir():
                    undo.before_change(job.id, target / item.filename)
        target.mkdir(parents=True, exist_ok=True)
        z.extractall(target)
    touch(job, target)
    return {"folder": str(target), "files": sum(not i.is_dir() for i in items)}
