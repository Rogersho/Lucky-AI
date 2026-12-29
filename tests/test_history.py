import json
import threading

import pytest

from server import config, history


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(history, "_current", None)
    return tmp_path


def test_old_history_moves_in_once_and_keeps_a_backup(folder):
    old = [{"time": "2026-12-23T13:00:00", "command": "newest", "outcome": "done", "answer": "ok", "steps": ["a", "b"]},
           {"time": "2026-12-23T12:00:00", "command": "oldest", "outcome": "error", "answer": "", "forgotten": True}]
    (folder / "history.json").write_text(json.dumps(old), encoding="utf-8")
    items = history.load()
    assert [(i["command"], i["steps"], i["forgotten"]) for i in items] == [
        ("newest", ["a", "b"], False), ("oldest", [], True)]
    assert not (folder / "history.json").exists()
    assert json.loads((folder / "history.json.bak").read_text(encoding="utf-8")) == old
    assert len(history.load()) == 2


def test_a_damaged_old_file_is_kept(folder):
    (folder / "history.json").write_text("{broken", encoding="utf-8")
    assert history.load() == []
    assert (folder / "history.json.bak").read_text(encoding="utf-8") == "{broken"


def test_steps_keep_their_order(folder):
    for event in ({"type": "started", "text": "send it"}, {"type": "plan", "text": "I will send it"},
                  {"type": "plan_closed", "agreed": True}, {"type": "step", "action": "click", "text": "Send"},
                  {"type": "auto_approved", "text": 'Press "Send"'}, {"type": "step_done", "ok": True}):
        history.record(event)
    assert history.load()[0]["steps"] == ["[plan] I will send it", "[user agreed to the plan]",
                                          '[approved automatically] Press "Send"', "[ok] click: Send"]
    assert history.load()[0]["outcome"] == "interrupted"


def test_clear_really_deletes(folder):
    (folder / "history.json").write_text(json.dumps([{"time": "t", "command": "very private words", "outcome": "done"}]),
                                         encoding="utf-8")
    history.load()
    history.record({"type": "started", "text": "more private words"})
    history.clear()
    history.record({"type": "step", "action": "click", "text": "private step"})  # still running when cleared
    assert history.load() == []
    for file in folder.iterdir():
        assert b"private" not in file.read_bytes()


def test_only_the_latest_tasks_are_kept(folder):
    for n in range(history.LIMIT + 3):
        history.record({"type": "started", "text": str(n)})
        history.record({"type": "reply", "text": "x"})
    items = history.load()
    assert len(items) == history.LIMIT and items[-1]["command"] == "3"
    with history._db() as db:
        assert db.execute("SELECT count(*) FROM steps").fetchone()[0] == history.LIMIT


def test_reading_while_saving(folder):
    history.record({"type": "started", "text": "busy"})
    threads = [threading.Thread(target=lambda: [history.load() for _ in range(15)]) for _ in range(3)]
    for t in threads:
        t.start()
    for n in range(20):
        history.record({"type": "reply", "text": str(n)})
    for t in threads:
        t.join()
    assert len(history.load()[0]["steps"]) == 20


def test_a_broken_database_does_not_stop_the_task(folder):
    (folder / "memory.db").write_bytes(b"not a database" * 100)
    history.record({"type": "started", "text": "x"})
