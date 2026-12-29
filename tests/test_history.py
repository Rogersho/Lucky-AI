import json
import threading

import pytest

from server import config, history


def test_old_tasks_move_to_sqlite_once_and_keep_a_backup():
    config.DATA.mkdir()
    old = [{"time": "2026-12-25T10:00:00", "command": "newer", "outcome": "done", "answer": "ok", "steps": ["[ok] a", "[ok] b"]},
           {"time": "2026-12-24T10:00:00", "command": "older", "outcome": "stopped", "steps": [], "forgotten": True}]
    (config.DATA / "history.json").write_text(json.dumps(old), encoding="utf-8")
    items = history.load()
    assert [(i["command"], i["outcome"], i["steps"], i["forgotten"]) for i in items] == [
        ("newer", "done", ["[ok] a", "[ok] b"], False), ("older", "stopped", [], True)]
    assert not (config.DATA / "history.json").exists()
    assert json.loads((config.DATA / "history.json.bak").read_text(encoding="utf-8")) == old
    assert len(history.load()) == 2


def test_version_1_memory_is_upgraded_without_losing_tasks():
    import sqlite3
    config.DATA.mkdir()
    db = sqlite3.connect(config.DATA / "memory.db")
    for statement in history.SCHEMA:
        db.execute(statement)
    db.execute("INSERT INTO tasks (time, command, outcome) VALUES ('2026-12-25T10:00:00', 'kept', 'done')")
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()
    assert history.load()[0]["command"] == "kept" and history.load()[0]["plan"] == {}


def test_a_crash_leaves_the_task_interrupted_and_resumable():
    task = history.create("two parts")
    history.update(task, plan={"parts": [{"title": "a", "done": True}, {"title": "b", "done": False}]})
    history.interrupted()  # the next start of the server
    assert history.get(task)["outcome"] == "interrupted" and history.unfinished()[0]["id"] == task


def test_clear_really_removes_everything():
    history.create("secret words")
    history.clear()
    assert history.load() == [] and b"secret words" not in (config.DATA / "memory.db").read_bytes()


def test_steps_of_a_cleared_task_are_ignored():
    task = history.create("x")
    history.clear()
    assert history.add_step(task, "late") is None


def test_facts_permissions_and_saved_tasks():
    history.remember("Eric is my brother")
    history.remember("Eric is my brother")
    fact = history.rows("facts")[0]
    history.remember("Eric is my cousin", replaces=fact["id"])
    assert [f["text"] for f in history.rows("facts")] == ["Eric is my cousin"]
    history.allow("send", "whatsapp.exe", "Eric")
    assert history.allowed("send", "whatsapp.exe", "eric") and not history.allowed("send", "whatsapp.exe", "Ann")
    history.save_task("Monday report", "make it", {"parts": []})
    history.save_task("monday REPORT", "make it better", {"parts": []})
    assert [s["command"] for s in history.rows("saved")] == ["make it better"]


def test_notes_skip_forgotten_tasks():
    history.create("old")
    history.forget()
    new = history.create("new")
    assert "new" in history.notes() and "old" not in history.notes() and history.notes(skip=new) == ""


@pytest.mark.parametrize("table", ["tasks", "x; DROP TABLE tasks"])
def test_only_known_lists_can_be_read(table):
    with pytest.raises(AssertionError):
        history.rows(table)


def test_a_damaged_old_file_is_kept():
    config.DATA.mkdir()
    (config.DATA / "history.json").write_text("{broken", encoding="utf-8")
    assert history.load() == []
    assert (config.DATA / "history.json.bak").read_text(encoding="utf-8") == "{broken"


def test_only_the_latest_tasks_are_kept(monkeypatch):
    monkeypatch.setattr(history, "LIMIT", 5)
    for n in range(8):
        history.add_step(history.create(str(n)), "x")
    assert [t["command"] for t in history._tasks(limit=99)] == ["7", "6", "5", "4", "3"]
    with history._db() as db:
        assert db.execute("SELECT count(*) FROM steps").fetchone()[0] == 5


def test_reading_while_saving():
    task = history.create("busy")
    threads = [threading.Thread(target=lambda: [history.load() for _ in range(15)]) for _ in range(3)]
    for t in threads:
        t.start()
    for n in range(20):
        history.add_step(task, str(n))
    for t in threads:
        t.join()
    assert history.get(task)["steps"] == [str(n) for n in range(20)]


def test_a_damaged_memory_is_set_aside_not_deleted():
    config.DATA.mkdir()
    (config.DATA / "memory.db").write_bytes(b"not a database" * 100)
    history.interrupted()
    assert history.create("x") == 1
    assert next(config.DATA.glob("memory-damaged-*.db")).read_bytes().startswith(b"not a database")
