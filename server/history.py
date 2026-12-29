"""Lucky AI's memory: recent tasks, step by step, kept only on this computer in one SQLite file.

Saved after every step, so an interrupted task can be continued even after a crash or restart."""
import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from . import config

log = logging.getLogger("lucky_ai.history")
LIMIT = 50
REMEMBER = 6       # tasks given to the AI
DETAILED = 2       # of those, how many include their steps
SCHEMA = (
    "CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, command TEXT NOT NULL, "
    "outcome TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', forgotten INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE steps (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, text TEXT NOT NULL)",
    "CREATE INDEX steps_by_task ON steps(task_id)",
)
_current = None    # the task that is running now


def _old_file():
    return config.DATA / "history.json"  # used before SQLite


def _backup():
    return config.DATA / "history.json.bak"


@contextmanager
def _db():
    """One short transaction. Each call has its own connection, because several threads use the memory."""
    config.DATA.mkdir(exist_ok=True)
    db = sqlite3.connect(config.DATA / "memory.db", timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")  # cleared history must really be gone
        db.execute("BEGIN IMMEDIATE")
        try:
            new = db.execute("PRAGMA user_version").fetchone()[0] == 0
            if new:
                for statement in SCHEMA:
                    db.execute(statement)
                _import_old(db)
                db.execute("PRAGMA user_version = 1")
            yield db
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        if _old_file().exists():
            _old_file().replace(_backup())  # only after its tasks are safely saved
    finally:
        db.close()


def _import_old(db) -> None:
    try:
        items = json.loads(_old_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for item in reversed(items):  # the old file had the newest first
        task = db.execute("INSERT INTO tasks (time, command, outcome, answer, forgotten) VALUES (?, ?, ?, ?, ?)", (
            item["time"], item["command"], item["outcome"], item.get("answer", ""),
            bool(item.get("forgotten")))).lastrowid
        db.executemany("INSERT INTO steps (task_id, text) VALUES (?, ?)", [(task, s) for s in item.get("steps", [])])


def load() -> list[dict]:
    """Newest first."""
    with _db() as db:
        items = [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY id DESC")]
        steps = {item["id"]: [] for item in items}
        for row in db.execute("SELECT task_id, text FROM steps ORDER BY id"):
            steps[row["task_id"]].append(row["text"])
    for item in items:
        item["steps"] = steps[item["id"]]
        item["forgotten"] = bool(item["forgotten"])
    return items


def record(event: dict) -> None:
    """Follow the agent's events. A task counts as interrupted until it reports how it ended."""
    try:
        _record(event)
    except (sqlite3.Error, OSError) as error:
        log.error("Could not save the task: %s", type(error).__name__)  # the task itself goes on


def _record(event: dict) -> None:
    global _current
    kind = event["type"]
    if kind == "started":
        _current = None
        with _db() as db:
            task = db.execute("INSERT INTO tasks (time, command, outcome) VALUES (?, ?, 'interrupted')", (
                datetime.now().isoformat(timespec="seconds"), event["text"])).lastrowid
            db.execute("DELETE FROM tasks WHERE id NOT IN (SELECT id FROM tasks ORDER BY id DESC LIMIT ?)", (LIMIT,))
        _current = task
        return
    if _current is None or kind not in ("step", "step_done", "finished", "plan", "plan_shown", "plan_closed",
                                        "reply", "auto_approved"):
        return
    with _db() as db:
        if not db.execute("SELECT 1 FROM tasks WHERE id = ?", (_current,)).fetchone():
            return  # cleared while it was running

        def add(text):
            db.execute("INSERT INTO steps (task_id, text) VALUES (?, ?)", (_current, text))

        def change_last(change):
            last = db.execute("SELECT id, text FROM steps WHERE task_id = ? ORDER BY id DESC", (_current,)).fetchone()
            if last:
                db.execute("UPDATE steps SET text = ? WHERE id = ?", (change(last["text"]), last["id"]))
            return last and last["text"]
        if kind == "auto_approved":
            # Goes before the step it belongs to, so the step keeps its place as the latest one.
            note = f"[approved automatically] {event['text']}"
            add(change_last(lambda _: note) or note)
        elif kind == "step":
            add(f"[not finished] {event['action']}: {event['text']}")
        elif kind == "step_done":
            change_last(lambda text: text.replace("[not finished]", "[ok]" if event["ok"] else "[failed]", 1))
        elif kind in ("plan", "plan_shown"):
            add(f"[plan] {event['text']}")
        elif kind == "plan_closed" and event["agreed"]:
            add("[user agreed to the plan]")
        elif kind == "reply":
            add(f"[user replied] {event['text']}")
        elif kind == "finished":
            db.execute("UPDATE tasks SET outcome = ?, answer = ? WHERE id = ?",
                       (event["outcome"], event["text"], _current))


def forget() -> None:
    """Start a new conversation: keep the list for the user, but stop giving these tasks to the AI."""
    with _db() as db:
        db.execute("UPDATE tasks SET forgotten = 1")


def clear() -> None:
    """Delete every task, including the backup of the old history file."""
    with _db() as db:
        db.execute("DELETE FROM tasks")
    _backup().unlink(missing_ok=True)


def notes(skip_current: bool = True) -> str:
    """The memory given to the AI, oldest first so the last entry is the latest task."""
    items = [i for i in load()[1 if skip_current else 0:] if not i["forgotten"]][:REMEMBER]
    lines = []
    for index, item in reversed(list(enumerate(items))):
        lines.append(f"- {item['time'][:16]} | asked: {item['command'][:500]} | {item['outcome']}"
                     + (f" | {item['answer'][:300]}" if item["answer"] else ""))
        if index < DETAILED:
            lines += [f"    {s[:200]}" for s in item["steps"][-20:]]
    return "\n".join(lines)
