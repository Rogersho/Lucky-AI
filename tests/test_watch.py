"""Watching the computer, several tasks at once, and private apps. No real AI, windows or mouse."""
import io
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from server import config, job as job_module, private, watch
from server.providers import Call, Turn
from server.safety import Risk
from server.win.uia import Element
from server.win.windows import Open
from tests.test_agent import CLICK, FakeDesktop, FakeSession, call, plan, rig  # noqa: F401

TITLE = ["WhatsApp"]


def png(shade=0):
    data = io.BytesIO()
    Image.new("L", (200, 200), shade).save(data, "PNG")
    return data.getvalue()


@pytest.fixture(autouse=True)
def screen_of_the_user(rig, monkeypatch):  # noqa: F811
    TITLE[:] = ["WhatsApp"]
    monkeypatch.setattr(watch, "POLL", 0.01)
    monkeypatch.setattr(watch, "AGAIN", 0)
    monkeypatch.setattr(watch.windows, "everything", lambda: [Open(TITLE[0], 5, "whatsapp.exe"), Open("Bank", 6, "bank.exe")])
    monkeypatch.setattr(watch.screen, "window_png", lambda hwnd: png())
    monkeypatch.setattr(job_module.screen, "idle_seconds", lambda: 999.0)


def watching(*parts, **more): return plan(*parts, kind="watch", minutes=30, apps=["WhatsApp"], **more)


NOTHING = {"new": [], "needs": [], "drafts": [], "ideas": []}
MESSAGE = {"new": [{"from": "Eric", "what": "asks when you come"}], "needs": ["Eric waits for a time"],
           "drafts": [{"to": "Eric", "text": "I will tell you soon."}], "ideas": []}


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("it did not happen")


def test_it_shows_the_rules_first_and_reports_new_messages(rig):  # noqa: F811
    r = rig([watching(), NOTHING, MESSAGE])
    r.agent.start("Watch my computer for 30 minutes")
    rows = [p["title"] for p in r.wait("plan")["parts"]]
    assert "30 minutes" in rows[0] and "WhatsApp" in rows[1] and "leave for you" in rows[-1]
    assert len(r.questions) == 1  # nothing was looked at before the yes
    r.agent.agree(r.job.pending["id"])
    until(lambda: len(r.questions) == 2)
    assert r.job.view()["until"] > time.time() + 1700
    time.sleep(0.1)
    assert len(r.questions) == 2  # nothing changed, so the AI was not asked again
    TITLE[0] = "(1) WhatsApp"
    until(lambda: len(r.questions) == 3)
    r.job.until = time.time()
    end = r.wait("finished")
    assert end["outcome"] == "done"
    for words in ("Needs you now\n- Eric waits", "WhatsApp, Eric: asks when", "Drafts, not sent\n- WhatsApp, to Eric"):
        assert words in end["text"]
    assert "Bank" not in str(r.questions[1:])  # an app the user did not allow
    assert list(config.tasks_folder().glob("*Watch report.txt"))


def test_risky_steps_are_left_for_the_user(rig):  # noqa: F811
    r = rig([watching("Answer Eric"), NOTHING], CLICK, Turn(calls=[Call("2", "cannot_do", {"reason": "Sending is for you."})]))
    r.agent.start("Watch and answer Eric")
    r.agent.agree(r.wait("plan")["id"])
    until(lambda: r.job.list.parts[0].fails)
    r.job.until = time.time()
    end = r.wait("finished")
    assert "Send" in end["text"].split("Needs you now")[1] and "Not finished\n- Answer Eric" in end["text"]
    assert FakeDesktop.done == [] and not [e for e in r.events if e["type"] == "approval"]


def test_a_job_is_done_while_watching_and_stop_still_reports(rig):  # noqa: F811
    r = rig([watching("Make a list"), NOTHING], Turn("The list is ready."))
    r.agent.start("Watch and make a list")
    r.agent.agree(r.wait("plan")["id"])
    until(lambda: r.job.list.parts[0].done and r.job.report.done)
    r.agent.stop()
    end = r.wait("finished")
    assert end["outcome"] == "stopped" and "Done\n- Make a list" in end["text"] and "stopped it early" in end["text"]


def test_only_the_allowed_message_to_the_allowed_person_may_go(rig):  # noqa: F811
    r = rig([watching(allowed=[{"to": "Eric", "what": "I am busy until 5"}, {"to": "Ann"}]), NOTHING])
    r.agent.start("Watch. You may tell Eric only that I am busy until 5")
    r.agent.agree(r.wait("plan")["id"])
    until(lambda: len(r.questions) == 2)
    job = r.job
    assert [a["to"] for a in job.plan.allowed] == ["Eric"]  # Ann had no limit, so nothing is allowed
    r.brain[:] = [{"ok": True}]
    assert watch.allowed(job, Risk("send", "Send", "whatsapp.exe", "Eric"), "Busy until 5")
    r.brain[:] = [{"ok": False}]
    assert not watch.allowed(job, Risk("send", "Send", "whatsapp.exe", "Eric"), "I will pay you")
    for risk in (Risk("send", "Send", "whatsapp.exe", "Ann"), Risk("send", "Send", "whatsapp.exe"),
                 Risk("delete", "Delete", "whatsapp.exe", "Eric")):
        assert not watch.allowed(job, risk, "Busy until 5")
    job.suspicious = True
    assert not watch.allowed(job, Risk("send", "Send", "whatsapp.exe", "Eric"), "Busy until 5")


def test_it_waits_while_the_user_uses_the_computer(rig, monkeypatch):  # noqa: F811
    idle = [0.0]
    monkeypatch.setattr(job_module.screen, "idle_seconds", lambda: idle[0])
    FakeDesktop.target = Element("Chat", "ButtonControl")
    r = rig([watching("Open a chat"), NOTHING], call(intent="Open"), call(intent="Open"), Turn("Open."))
    r.agent.start("Watch and open a chat")
    r.agent.agree(r.wait("plan")["id"])
    until(lambda: "so I wait" in r.job.note)
    assert FakeDesktop.done == []
    idle[0] = 999.0
    until(lambda: r.job.list.parts[0].done)
    assert FakeDesktop.done


def test_half_drawn_and_flickering_windows_do_not_cost_money():
    eye = watch.Eye("x")
    a, b, c = (watch.small(png(s)) for s in (0, 100, 200))
    assert eye.changed(("x",), a) and not eye.changed(("x",), a)
    assert not eye.changed(("x",), b)      # it moves
    assert not eye.changed(("x",), c)      # it still moves
    assert eye.changed(("x",), c)          # now it stands still
    assert not eye.changed(("x",), c)


# Several tasks
def test_file_tasks_run_together_and_the_same_file_waits(rig):  # noqa: F811
    r = rig([plan("One", screen=False), plan("Two", screen=False)])
    gate = {"go": False}

    def slow():
        until(lambda: gate["go"])
        return Turn("ok")
    r.agent.make_session = lambda settings, key, screen_on=True: FakeSession([slow], screen_on)
    r.agent.start("one")
    r.agent.start("two")
    until(lambda: sum(bool(j.work_began) for j in r.agent.jobs.values()) == 2)
    first, second = list(r.agent.jobs.values())
    r.agent.lock_file(first, r"C:\a.txt")
    r.agent.lock_file(first, r"C:\A.TXT")
    assert r.agent.files[r"c:\a.txt"] == first.id
    gate["go"] = True
    r.wait("finished", 2)
    r.agent.lock_file(second, r"C:\a.txt")  # free again


def test_mouse_tasks_take_turns_and_the_user_can_reorder(rig):  # noqa: F811
    FakeDesktop.target = Element("Chat", "ButtonControl")
    gate = {"go": False}

    def slow():
        until(lambda: gate["go"])
        return Turn("ok")
    r = rig([plan("One", title="One"), plan("Two", title="Two"), plan("Three", title="Three")], slow, Turn("ok"), Turn("ok"))
    for name in ("one", "two", "three"):
        r.agent.start(name)
        until(lambda: len([j for j in r.agent.jobs.values() if j.has_screen or j.state == "queued"]) == len(r.agent.jobs))
    jobs = {j.plan.title: j.id for j in r.agent.jobs.values()}
    assert sum(j.has_screen for j in r.agent.jobs.values()) == 1
    r.agent.reorder([jobs["Three"], jobs["Two"]])
    gate["go"] = True
    r.wait("finished", 3)
    order = [e["task"] for e in r.events if e["type"] == "finished"]
    assert order == [jobs["One"], jobs["Three"], jobs["Two"]]


# Private apps
def test_private_apps_are_never_listed_or_opened():
    from server.tools import ToolError
    from server.tools.browser import _allowed_url
    from server.win import windows
    cfg = config.load()
    cfg["settings"]["private_apps"] = ["bank", "My Diary"]
    config.save(cfg)
    assert private.is_private("My Bank - Chrome") and private.is_private("", "mydiary.exe") and not private.is_private("Excel")
    assert windows.hidden(Open("Bank of Kigali", 1, "chrome.exe"))
    with pytest.raises(ToolError):
        _allowed_url("https://bank.example.com")


def test_two_tasks_that_name_each_other_do_not_wait_forever(rig):  # noqa: F811
    agent, waited = rig([]).agent, []

    class Waited(Exception):
        pass

    def fake(number, after):
        return SimpleNamespace(id=number, text=f"task {number}", state="planning", note="", has_screen=False, work_began=False,
                               plan=SimpleNamespace(after=after, screen=False), show=lambda state, note: waited.append(number))
    first, second = fake(3, 4), fake(4, 3)
    agent.jobs = {3: first, 4: second}

    def idle(job):
        raise Waited
    agent._idle = idle
    agent.wait_turn(first)  # returns at once
    with pytest.raises(Waited):
        agent.wait_turn(second)
    assert waited == [4]
    agent.jobs = {}
