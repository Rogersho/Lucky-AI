"""Keeps a copy of every file before Lucky AI changes it, so a whole task can be undone."""
import ctypes
import shutil
from ctypes import wintypes
from pathlib import Path

from . import config, history

BIGGEST = 300 * 1024 * 1024  # larger files are not copied; the user is asked instead


class _FileOp(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("aborted", wintypes.BOOL),
                ("mappings", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]


def recycle(path: Path) -> None:
    """To the Recycle Bin. Windows warns by itself if a drive has none."""
    names = ctypes.create_unicode_buffer(str(path) + "\0")
    op = _FileOp(None, 3, ctypes.cast(names, wintypes.LPCWSTR), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.aborted or path.exists():
        raise OSError(f"{path.name} could not be moved to the Recycle Bin.")


def size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else path.stat().st_size


def _copy(task: int, path: Path) -> str:
    folder = config.DATA / "undo" / str(task)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{len(list(folder.iterdir()))} {path.name}"
    shutil.copytree(path, target) if path.is_dir() else shutil.copy2(path, target)
    return str(target)


def before_change(task: int, path: Path) -> None:
    """Call before writing to a file. Works for new files too."""
    if path.exists():
        if size(path) > BIGGEST:
            raise OSError(f"{path.name} is too large to back up, so it was not changed.")
        history.add_change(task, "changed", str(path), _copy(task, path))
    else:
        history.add_change(task, "created", str(path))


def before_delete(task: int, path: Path) -> None:
    if size(path) > BIGGEST:
        raise OSError(f"{path.name} is too large to back up, so it was not deleted.")
    history.add_change(task, "deleted", str(path), _copy(task, path))


def after_move(task: int, old: Path, new: Path) -> None:
    history.add_change(task, "moved", str(old), str(new))


def _put_back(copy: Path, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        recycle(path)  # it may hold newer work, so it is not simply replaced
    shutil.copytree(copy, path) if copy.is_dir() else shutil.copy2(copy, path)


def undo(task: int) -> tuple[list[str], list[str]]:
    """Newest change first. Returns what was undone and what could not be."""
    done, failed = [], []
    for change in history.changes(task):
        path, other = Path(change["path"]), Path(change["other"])
        try:
            if change["kind"] == "created":
                if path.exists():
                    recycle(path)
                done.append(f"removed {path.name}")
            elif change["kind"] == "moved":
                if path.exists():
                    raise OSError("a new file has the old name")
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(other), str(path))
                done.append(f"moved {path.name} back")
            else:
                _put_back(other, path)
                done.append(f"restored {path.name}")
            history.mark_undone(change["id"])
        except OSError as error:
            failed.append(f"{path.name}: {error.strerror or error}")
    return done, failed


def lost(task: int) -> list[str]:
    """Files this task had a copy of that are gone, although it did not move or delete them."""
    known = history.changes(task)
    removed = {c["path"].lower() for c in known if c["kind"] in ("deleted", "moved")}
    parents = tuple(p + "\\" for p in removed)
    return list(dict.fromkeys(c["path"] for c in known if c["kind"] == "changed" and not Path(c["path"]).exists()
                              and c["path"].lower() not in removed and not c["path"].lower().startswith(parents or ("\0",))))


def restore_one(task: int, path: str) -> bool:
    copy = next((c["other"] for c in history.changes(task) if c["path"] == path and c["kind"] == "changed"), "")
    try:
        _put_back(Path(copy), Path(path))
        return True
    except OSError:
        return False


def clean() -> None:
    """Copies of tasks that are no longer in the list are not needed."""
    folder = config.DATA / "undo"
    if folder.exists():
        keep = {str(t["id"]) for t in history.load()}
        for item in folder.iterdir():
            if item.name not in keep:
                shutil.rmtree(item, ignore_errors=True)
