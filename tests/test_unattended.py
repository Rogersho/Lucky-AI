"""Tests for unattended operation, scheduling, direct system tools, and audit bug fixes."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from server import config, cost, history, planner, scheduler, tools, undo
from server.agent import Agent
from server.app import create_app
from server.providers import Call, Turn
from server.providers.openai_compat import OpenAICompatSession
from server.tools.system import _command_risk
from server.win import input as inp, power


def _dummy_job(tmp_path):
    agent = NS(lock_file=lambda j, p: None)
    return NS(id=history.create("tool test"), agent=agent, list=None, touched=[], app="",
              rest=lambda: None, check=lambda: None)


def test_scheduler_compute_next_and_tick():
    now = datetime(2026, 12, 30, 10, 0, 0)
    assert scheduler.compute_next("daily", "14:30", now) == "2026-12-30T14:30:00"
    assert scheduler.compute_next("daily", "09:00", now) == "2026-12-31T09:00:00"
    assert scheduler.compute_next("interval", "45", now) == "2026-12-30T10:45:00"
    assert scheduler.compute_next("once", "2026-12-30T12:00", now) == "2026-12-30T12:00:00"
    with pytest.raises(ValueError):
        scheduler.compute_next("daily", "25:99", now)
    with pytest.raises(ValueError):
        scheduler.compute_next("interval", "0", now)

    due_once = scheduler.create_schedule("One-shot", "check disk", "once", "2026-12-30T09:55:00", now=now)
    due_daily = scheduler.create_schedule("Daily", "organize", "daily", "09:50", now=datetime(2026, 12, 30, 9, 0, 0))
    started = []

    class FakeAgent:
        def start_unattended(self, command, title="", schedule_id=0):
            started.append((command, title, schedule_id))
            return NS(id=len(started))

    sched = scheduler.Scheduler(FakeAgent(), poll_seconds=60)
    ids = sched.tick(now=now)
    assert ids == [1, 2]
    assert [s[0] for s in started] == ["organize", "check disk"]
    assert history.get_schedule(due_once["id"])["enabled"] is False
    assert history.get_schedule(due_daily["id"])["next_run"] == "2026-12-31T09:50:00"


def test_schedules_api_crud(monkeypatch):
    monkeypatch.setattr(config, "get_key", lambda p: "")
    with TestClient(create_app()) as client:
        auth = {"Authorization": f"Bearer {config.token()}"}
        assert client.get("/api/schedules").status_code == 401
        r = client.post("/api/schedules", json={
            "name": "Morning check", "command": "check disk space", "kind": "daily", "spec": "08:30",
        }, headers=auth)
        assert r.status_code == 200
        sid = r.json()["id"]
        assert len(client.get("/api/schedules", headers=auth).json()) == 1
        upd = client.put(f"/api/schedules/{sid}", json={"enabled": False}, headers=auth)
        assert upd.status_code == 200 and upd.json()["enabled"] is False
        assert client.delete(f"/api/schedules/{sid}", headers=auth).status_code == 200
        assert client.get("/api/schedules", headers=auth).json() == []


def test_command_risk_classification():
    assert _command_risk(None, {"command": "git status"}) is None
    assert _command_risk(None, {"command": "dir"}) is None
    assert _command_risk(None, {"command": "git status; del foo"}).action == "run"
    risk = _command_risk(None, {"command": "Remove-Item C:\\temp -Recurse"})
    assert risk is not None and risk.serious is True
    risk2 = _command_risk(None, {"command": "python script.py"})
    assert risk2 is not None and risk2.serious is False


def test_run_command_and_system_info_and_processes(tmp_path):
    job = _dummy_job(tmp_path)
    out = tools.REGISTRY["run_command"].run(job, {"command": "echo hello_lucky"})
    assert out["exit_code"] == 0 and "hello_lucky" in out["stdout"]

    info = tools.REGISTRY["system_info"].run(job, {})
    assert info["memory_total_gb"] > 0 and info["disk_total_gb"] > 0
    assert isinstance(info["screen_locked"], bool)

    procs = tools.REGISTRY["list_processes"].run(job, {"filter": "python"})
    assert isinstance(procs["processes"], list)


def test_edit_file_and_search_in_files(tmp_path):
    job = _dummy_job(tmp_path)
    f = tmp_path / "notes.txt"
    f.write_text("alpha beta alpha\n", encoding="utf-8")
    res = tools.REGISTRY["edit_file"].run(job, {"path": str(f), "find": "alpha", "replace": "gamma"})
    assert res["replaced"] == 1
    assert f.read_text(encoding="utf-8") == "gamma beta alpha\n"

    res2 = tools.REGISTRY["edit_file"].run(job, {"path": str(f), "find": "a", "replace": "A", "all": True})
    assert res2["replaced"] >= 2

    # Undo restores original
    done, failed = undo.undo(job.id)
    assert done and not failed

    # Search in files skips secrets
    (tmp_path / ".env").write_text("needle=secret\n", encoding="utf-8")
    (tmp_path / "code.py").write_text("x = 'needle_here'\n", encoding="utf-8")
    found = tools.REGISTRY["search_in_files"].run(job, {"folder": str(tmp_path), "query": "needle"})
    assert found["count"] == 1 and "code.py" in found["matches"][0]


def test_vk_rejects_unmappable_char_and_move_calls_check(monkeypatch):
    with pytest.raises(ValueError):
        inp._vk("\u2603")  # snowman has no VK code; previously c_int restype missed -1

    calls = []
    monkeypatch.setattr(inp.time, "sleep", lambda _: None)
    monkeypatch.setattr(inp.user32, "SetCursorPos", lambda x, y: True)
    inp.move(10, 10, glide=0.05, check=lambda: calls.append(1))
    assert len(calls) >= 1


def test_power_acquire_release_and_cost():
    power.acquire(display=False)
    power.release()
    assert isinstance(power.is_screen_locked(), bool)
    assert cost.price("gpt-4o", (1_000_000, 0)) == pytest.approx(2.50)
    assert cost.price("claude-sonnet-4-20250514", (1_000_000, 0)) == pytest.approx(3.00)


def test_openai_strips_extra_message_fields():
    msg = NS(
        content="done", tool_calls=None,
        model_dump=lambda **k: {"role": "assistant", "content": "done", "reasoning": "secret thoughts", "refusal": None},
    )
    client = NS(chat=NS(completions=NS(create=lambda **k: NS(choices=[NS(message=msg)]))))
    session = OpenAICompatSession({"model": "m"}, "k", client)
    session.send("hi", None)
    assert session.messages[-1] == {"role": "assistant", "content": "done"}


def test_planner_understands_schedule_and_agent_interactive_stop():
    data = {"kind": "schedule", "title": "Clean Downloads", "reply": "Organize Downloads",
            "schedule_kind": "daily", "schedule_spec": "09:00"}
    p = planner.understand(data, "Every day at 9am organize Downloads")
    assert p.kind == "schedule" and p.schedule_kind == "daily" and p.schedule_spec == "09:00"

    # interactive_only stop leaves away jobs alive
    agent = Agent(lambda e: None)
    j1 = NS(id=1, away=False, stopped=False)
    j1.stop = lambda: setattr(j1, "stopped", True)
    j2 = NS(id=2, away=True, stopped=False)
    j2.stop = lambda: setattr(j2, "stopped", True)
    agent.jobs = {1: j1, 2: j2}
    agent.stop(interactive_only=True)
    assert j1.stopped is True and j2.stopped is False
    agent.stop()
    assert j2.stopped is True
