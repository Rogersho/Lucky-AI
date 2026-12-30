"""Memory: tasks, proof, facts about the user, saved tasks, permissions and cost. One private SQLite file.

Saved after every step, so an interrupted task can be continued even after a crash or restart."""
import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

from . import config

log = logging.getLogger("lucky_ai.memory")
LIMIT = 200
REMEMBER = 8       # tasks given to the AI
SCHEMA = (
    "CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, command TEXT NOT NULL, "
    "outcome TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', forgotten INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE steps (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, text TEXT NOT NULL)",
    "CREATE INDEX steps_by_task ON steps(task_id)",
)
SECOND = (  # version 2: the brain
    "ALTER TABLE tasks ADD COLUMN plan TEXT NOT NULL DEFAULT '{}'",
    "ALTER TABLE tasks ADD COLUMN cost REAL NOT NULL DEFAULT 0",
    "ALTER TABLE tasks ADD COLUMN tokens INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE tasks ADD COLUMN seconds REAL NOT NULL DEFAULT 0",
    "ALTER TABLE tasks ADD COLUMN unpriced INTEGER NOT NULL DEFAULT 0",
    "CREATE TABLE usage (day TEXT PRIMARY KEY, cost REAL NOT NULL, tokens INTEGER NOT NULL)",
    "CREATE TABLE facts (id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, text TEXT NOT NULL UNIQUE)",
    "CREATE TABLE saved (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, "
    "command TEXT NOT NULL, plan TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE permissions (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, app TEXT NOT NULL, "
    "contact TEXT NOT NULL DEFAULT '', UNIQUE(action, app, contact))",
    "CREATE TABLE app_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, app TEXT NOT NULL, note TEXT NOT NULL, "
    "UNIQUE(app, note))",
    "CREATE TABLE changes (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, kind TEXT NOT NULL, "
    "path TEXT NOT NULL, other TEXT NOT NULL DEFAULT '', undone INTEGER NOT NULL DEFAULT 0)",
)
THIRD = (  # version 3: scheduled unattended tasks
    "CREATE TABLE schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, command TEXT NOT NULL, "
    "kind TEXT NOT NULL, spec TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, "
    "next_run TEXT NOT NULL, last_run TEXT NOT NULL DEFAULT '', last_outcome TEXT NOT NULL DEFAULT '', "
    "away INTEGER NOT NULL DEFAULT 1)",
)
RUNNING = ("queued", "working")


def _old_file():
    return config.DATA / "history.json"  # used before SQLite


def _backup():
    return config.DATA / "history.json.bak"


def _set_aside_if_damaged() -> None:
    """A damaged memory must not stop Lucky AI. It is kept beside the new one, never deleted."""
    file = config.DATA / "memory.db"
    if file.exists() and file.stat().st_size and file.read_bytes()[:16] != b"SQLite format 3\0":
        log.error("The memory file is damaged. A new one was started.")
        file.replace(config.DATA / f"memory-damaged-{datetime.now():%Y%m%d-%H%M%S}.db")


@contextmanager
def _db():
    """One short transaction. Each call has its own connection, because several threads use the memory."""
    config.DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.DATA / "memory.db", timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA synchronous = NORMAL")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")  # cleared history must really be gone
        db.execute("BEGIN IMMEDIATE")
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA:
                    db.execute(statement)
                _import_old(db)
            if version < 2:
                for statement in SECOND:
                    db.execute(statement)
            if version < 3:
                for statement in THIRD:
                    db.execute(statement)
                db.execute("PRAGMA user_version = 3")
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


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# Tasks
def create(command: str) -> int:
    with _db() as db:
        task = db.execute("INSERT INTO tasks (time, command, outcome) VALUES (?, ?, 'working')",
                          (_now(), command)).lastrowid
        db.execute("DELETE FROM tasks WHERE id NOT IN (SELECT id FROM tasks ORDER BY id DESC LIMIT ?)", (LIMIT,))
    return task


def update(task: int, **fields) -> None:
    allowed = {"command", "outcome", "answer", "plan", "cost", "tokens", "seconds", "unpriced"}
    assert set(fields) <= allowed
    if "plan" in fields:
        fields["plan"] = json.dumps(fields["plan"], ensure_ascii=False)
    with _db() as db:
        db.execute(f"UPDATE tasks SET {', '.join(f'{f} = ?' for f in fields)} WHERE id = ?", (*fields.values(), task))


def add_step(task: int, text: str) -> int | None:
    with _db() as db:
        if db.execute("SELECT 1 FROM tasks WHERE id = ?", (task,)).fetchone():  # cleared while it was running?
            return db.execute("INSERT INTO steps (task_id, text) VALUES (?, ?)", (task, text)).lastrowid


def change_step(step: int | None, text: str) -> None:
    if step:
        with _db() as db:
            db.execute("UPDATE steps SET text = ? WHERE id = ?", (text, step))


def _tasks(where: str = "", values=(), limit: int = LIMIT) -> list[dict]:
    with _db() as db:
        items = [dict(r) for r in db.execute(f"SELECT * FROM tasks {where} ORDER BY id DESC LIMIT ?", (*values, limit))]
        for item in items:
            item["steps"] = [r["text"] for r in db.execute(
                "SELECT text FROM steps WHERE task_id = ? ORDER BY id", (item["id"],))]
            item["can_undo"] = bool(db.execute(
                "SELECT 1 FROM changes WHERE task_id = ? AND undone = 0", (item["id"],)).fetchone())
    for item in items:
        item["forgotten"] = bool(item["forgotten"])
        item["plan"] = json.loads(item["plan"])
    return items


def load() -> list[dict]:
    """Newest first."""
    return _tasks()


def get(task: int) -> dict | None:
    return next(iter(_tasks("WHERE id = ?", (task,))), None)


def interrupted() -> None:
    """At startup: whatever was still running did not finish."""
    _set_aside_if_damaged()
    with _db() as db:
        db.execute("UPDATE tasks SET outcome = 'interrupted' WHERE outcome IN ('queued', 'working')")


def unfinished() -> list[dict]:
    return [t for t in _tasks("WHERE outcome IN ('interrupted', 'partial', 'error', 'stopped')", limit=20)
            if t["plan"].get("parts") and not all(p["done"] for p in t["plan"]["parts"]) and not t["forgotten"]]


def forget() -> None:
    """Start a new conversation: keep the list for the user, but stop giving these tasks to the AI."""
    with _db() as db:
        db.execute("UPDATE tasks SET forgotten = 1")


def delete(task: int) -> None:
    with _db() as db:
        db.execute("DELETE FROM tasks WHERE id = ?", (task,))


def clear() -> None:
    """Delete every task, including the backup of the old history file."""
    with _db() as db:
        db.execute("DELETE FROM tasks")
    _backup().unlink(missing_ok=True)


def notes(skip: int = 0) -> str:
    """The recent conversation given to the AI, oldest first so the last entry is the latest task."""
    lines = []
    for item in reversed([t for t in _tasks("WHERE forgotten = 0 AND id != ?", (skip,), REMEMBER)]):
        lines.append(f"- task {item['id']} at {item['time'][:16]} | user: {item['command'][:400]} | {item['outcome']}"
                     + (f" | you: {item['answer'][:400]}" if item["answer"] else ""))
        for part in item["plan"].get("parts", []):
            lines.append(f"    [{'x' if part['done'] else ' '}] {part['title'][:150]}")
    return "\n".join(lines)


# Cost
def add_usage(task: int, tokens: tuple[int, int], cost: float | None) -> None:
    total = sum(tokens)
    with _db() as db:
        db.execute("UPDATE tasks SET cost = cost + ?, tokens = tokens + ?, unpriced = unpriced + ? WHERE id = ?",
                   (cost or 0, total, cost is None, task))
        db.execute("INSERT INTO usage VALUES (?, ?, ?) ON CONFLICT(day) DO UPDATE SET cost = cost + excluded.cost, "
                   "tokens = tokens + excluded.tokens", (date.today().isoformat(), cost or 0, total))


def today() -> dict:
    with _db() as db:
        row = db.execute("SELECT cost, tokens FROM usage WHERE day = ?", (date.today().isoformat(),)).fetchone()
    return dict(row) if row else {"cost": 0.0, "tokens": 0}


# Simple lists the user can see, edit and delete
LISTS = {"facts": "text", "permissions": "action, app, contact", "app_notes": "app, note",
         "saved": "name, command, plan"}


def rows(table: str) -> list[dict]:
    assert table in LISTS
    with _db() as db:
        items = [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY id")]
    for item in items:
        if "plan" in item:
            item["plan"] = json.loads(item["plan"])
    return items


def remove(table: str, row: int) -> None:
    assert table in LISTS
    with _db() as db:
        db.execute(f"DELETE FROM {table} WHERE id = ?", (row,))


def remember(text: str, replaces: int = 0) -> None:
    text = " ".join(text.split())[:300]
    with _db() as db:
        if replaces:
            db.execute("DELETE FROM facts WHERE id = ?", (replaces,))
        if text:
            db.execute("INSERT OR IGNORE INTO facts (time, text) VALUES (?, ?)", (_now(), text))


def facts() -> str:
    return "\n".join(f"- ({f['id']}) {f['text']}" for f in rows("facts")[-60:])


def allow(action: str, app: str, contact: str = "") -> None:
    with _db() as db:
        db.execute("INSERT OR IGNORE INTO permissions (action, app, contact) VALUES (?, ?, ?)",
                   (action, app, contact.lower()))


def allowed(action: str, app: str, contact: str = "") -> bool:
    with _db() as db:
        return bool(db.execute("SELECT 1 FROM permissions WHERE action = ? AND app = ? AND contact = ?",
                               (action, app, contact.lower())).fetchone())


def note_app(app: str, note: str) -> None:
    with _db() as db:
        db.execute("INSERT OR IGNORE INTO app_notes (app, note) VALUES (?, ?)", (app.lower(), " ".join(note.split())[:200]))
        db.execute("DELETE FROM app_notes WHERE app = ? AND id NOT IN (SELECT id FROM app_notes WHERE app = ? "
                   "ORDER BY id DESC LIMIT 6)", (app.lower(), app.lower()))


def app_notes(*apps: str) -> str:
    wanted = {a.lower().removesuffix(".exe") for a in apps if a}
    return "\n".join(f"- {n['app']}: {n['note']}" for n in rows("app_notes")
                     if n["app"].removesuffix(".exe") in wanted)


def save_task(name: str, command: str, plan: dict) -> None:
    with _db() as db:
        db.execute("INSERT INTO saved (name, command, plan) VALUES (?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
                   "command = excluded.command, plan = excluded.plan",
                   (" ".join(name.split())[:80], command, json.dumps(plan, ensure_ascii=False)))


def used_saved(row: int) -> None:
    with _db() as db:
        db.execute("UPDATE saved SET used = used + 1 WHERE id = ?", (row,))


# File changes, for Undo
def add_change(task: int, kind: str, path: str, other: str = "") -> int:
    with _db() as db:
        return db.execute("INSERT INTO changes (task_id, kind, path, other) VALUES (?, ?, ?, ?)",
                          (task, kind, path, other)).lastrowid


def changes(task: int) -> list[dict]:
    """Not undone yet, newest first."""
    with _db() as db:
        return [dict(r) for r in db.execute(
            "SELECT * FROM changes WHERE task_id = ? AND undone = 0 ORDER BY id DESC", (task,))]


def mark_undone(change: int) -> None:
    with _db() as db:
        db.execute("UPDATE changes SET undone = 1 WHERE id = ?", (change,))


# Scheduled unattended tasks
def add_schedule(name: str, command: str, kind: str, spec: str, next_run: str, away: bool = True) -> int:
    with _db() as db:
        return db.execute(
            "INSERT INTO schedules (name, command, kind, spec, enabled, next_run, away) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (" ".join(name.split())[:80], command.strip()[:4000], kind, spec.strip()[:60], next_run, int(bool(away))),
        ).lastrowid


def schedules() -> list[dict]:
    with _db() as db:
        items = [dict(r) for r in db.execute("SELECT * FROM schedules ORDER BY enabled DESC, next_run ASC, id ASC")]
    for item in items:
        item["enabled"] = bool(item["enabled"])
        item["away"] = bool(item["away"])
    return items


def get_schedule(schedule_id: int) -> dict | None:
    with _db() as db:
        row = db.execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["enabled"] = bool(item["enabled"])
    item["away"] = bool(item["away"])
    return item


def update_schedule(schedule_id: int, **fields) -> None:
    allowed = {"name", "command", "kind", "spec", "enabled", "next_run", "last_run", "last_outcome", "away"}
    assert set(fields) <= allowed
    if not fields:
        return
    if "enabled" in fields:
        fields["enabled"] = int(bool(fields["enabled"]))
    if "away" in fields:
        fields["away"] = int(bool(fields["away"]))
    with _db() as db:
        db.execute(f"UPDATE schedules SET {', '.join(f'{f} = ?' for f in fields)} WHERE id = ?",
                   (*fields.values(), schedule_id))


def delete_schedule(schedule_id: int) -> None:
    with _db() as db:
        db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))


def due_schedules(now_iso: str) -> list[dict]:
    with _db() as db:
        items = [dict(r) for r in db.execute(
            "SELECT * FROM schedules WHERE enabled = 1 AND next_run != '' AND next_run <= ? ORDER BY next_run ASC",
            (now_iso,),
        )]
    for item in items:
        item["enabled"] = True
        item["away"] = bool(item["away"])
    return items
