import threading
import time

import pytest

from server import agent as agent_module
from server.agent import Agent
from server.providers import Call, Turn
from server.safety import Context
from server.actions import Desktop
from server.win.uia import Element


class Shot:
    png = b"x"


class FakeSession:
    def __init__(self, turns): self.turns, self.replies, self.closed = list(turns), [], False
    def send(self, text, png):
        self.sent = text
        return self.turns.pop(0)
    def reply(self, results, png):
        self.replies.append(results)
        return self.turns.pop(0)
    def close(self): self.closed = True


class FakeDesktop(Desktop):
    done, target = [], Element("Send", "ButtonControl")
    def context(self, name, args, shot): return Context("app.exe", "App", type(self).target)
    def perform(self, name, args, shot, ctx):
        self.check()
        FakeDesktop.done.append(name)
        return {}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    FakeDesktop.done, FakeDesktop.target = [], Element("Send", "ButtonControl")
    monkeypatch.setattr(agent_module, "SETTLE", 0)
    monkeypatch.setattr(agent_module.config, "get_key", lambda _: "k")
    monkeypatch.setattr(agent_module.config, "DATA", tmp_path)
    monkeypatch.setattr(agent_module.windows, "everything", lambda: [])

    def build(*turns, talk=False):
        events, session = [], FakeSession(turns)
        return Agent(events.append, FakeDesktop, Shot, lambda *_: session, talk), events, session
    return build


def wait_for(events, kind):
    for _ in range(300):
        found = [e for e in events if e["type"] == kind]
        if found:
            return found[-1]
        time.sleep(0.01)
    raise AssertionError(f"no {kind}: {events}")


CLICK = Turn(calls=[Call("1", "click", {"x": 1, "y": 1, "intent": "Send it"})])


def test_nothing_happens_before_approval_then_runs(rig):
    a, events, session = rig(CLICK, Turn("Sent."))
    a.start("go")
    ask = wait_for(events, "approval")
    assert FakeDesktop.done == []
    a.approve("wrong-id", True)
    time.sleep(0.05)
    assert FakeDesktop.done == []
    a.approve(ask["id"], True)
    assert wait_for(events, "finished")["outcome"] == "done"
    assert FakeDesktop.done == ["click"] and not session.closed


def test_denied_does_nothing_and_ends(rig):
    a, events, session = rig(CLICK, Turn("Sent."))
    a.start("go")
    a.approve(wait_for(events, "approval")["id"], False)
    assert wait_for(events, "finished")["outcome"] == "stopped"
    assert FakeDesktop.done == [] and session.replies == []


def test_stop_during_approval(rig):
    a, events, _ = rig(CLICK, Turn("Sent."))
    a.start("go")
    wait_for(events, "approval")
    a.stop()
    assert wait_for(events, "finished")["outcome"] == "stopped"
    assert FakeDesktop.done == []


def test_changed_screen_cancels_an_approved_click(rig):
    a, events, session = rig(CLICK, Turn("Look again."))
    a.start("go")
    ask = wait_for(events, "approval")
    FakeDesktop.target = Element("Delete", "ButtonControl")
    a.approve(ask["id"], True)
    wait_for(events, "finished")
    assert FakeDesktop.done == [] and "error" in session.replies[0][0].data


def test_answer_after_stop_is_ignored(rig):
    release = threading.Event()
    a, events, session = rig(CLICK)
    original = session.send
    session.send = lambda *args: (release.wait(3), original(*args))[1]
    a.start("go")
    wait_for(events, "thinking")
    a.stop()
    assert wait_for(events, "finished")["outcome"] == "stopped"  # without waiting for the AI
    release.set()
    time.sleep(0.05)
    assert wait_for(events, "finished")["outcome"] == "stopped"
    assert FakeDesktop.done == []


def test_failed_task_is_remembered_and_success_is_not_repeated(rig):
    from server import history
    first = FakeSession([Turn(calls=[Call("1", "click", {"intent": "Open the chat"})])])
    first.reply = lambda *_: (_ for _ in ()).throw(RuntimeError())
    second = FakeSession([Turn("Done."), Turn("Again.")])
    sessions = [first, second]
    events = []
    a = Agent(lambda e: (history.record(e), events.append(e)), FakeDesktop, Shot, lambda *_: sessions.pop(0), False)
    FakeDesktop.target = Element("Chat", "ButtonControl")

    def go(text):
        events.clear()
        a.start(text)
        wait_for(events, "finished")
    go("message Eric")
    assert history.load()[0]["steps"] == ["[ok] click: Open the chat"]
    go("continue")
    assert "message Eric" in second.sent and "[ok] click: Open the chat" in second.sent
    assert second.sent.endswith("continue")
    go("thanks")
    assert "message Eric" not in second.sent  # this session already has the notes
    a.new_conversation()
    assert history.notes(skip_current=False) == "" and len(history.load()) == 3


PLAN = Turn(calls=[Call("p", "propose_plan", {"plan": "I will message Eric."})])
OPEN = Turn(calls=[Call("2", "click", {"intent": "Open the chat"})])


def test_nothing_is_touched_until_the_plan_is_agreed(rig):
    a, events, session = rig(PLAN, PLAN, OPEN, Turn("Done."), talk=True)
    FakeDesktop.target = Element("Chat", "ButtonControl")
    a.start("message Eric")
    wait_for(events, "plan")
    a.say("make it shorter")
    for _ in range(300):
        plans = [e for e in events if e["type"] == "plan"]
        if len(plans) == 2:
            break
        time.sleep(0.01)
    assert session.replies[0][0].data["user_reply"] == "make it shorter" and FakeDesktop.done == []
    a.approve(plans[1]["id"], True)  # an approval message cannot stand in for agreeing
    time.sleep(0.05)
    assert FakeDesktop.done == []
    a.agree(plans[1]["id"])
    assert wait_for(events, "finished")["outcome"] == "done"
    assert FakeDesktop.done == ["click"]


def test_model_that_skips_the_plan_is_held_back(rig):
    a, events, session = rig(OPEN, OPEN, Turn("Done."), talk=True)
    FakeDesktop.target = Element("Chat", "ButtonControl")
    a.start("open it")
    assert "Open the chat" in wait_for(events, "plan")["text"]
    assert FakeDesktop.done == []
    a.say("Yes!")
    wait_for(events, "finished")
    assert FakeDesktop.done == ["click"]


def test_a_reply_that_only_contains_yes_is_not_agreement():
    assert not agent_module.AGREED.fullmatch("yes but change the name")
    assert agent_module.AGREED.fullmatch("OK")


def test_plain_chat_needs_no_plan(rig):
    a, events, _ = rig(Turn("Hello!"), talk=True)
    a.start("hi")
    assert wait_for(events, "finished")["text"] == "Hello!"


@pytest.mark.parametrize("ok", [True, False])
def test_blocked_request_is_retried_only_if_the_user_approves(rig, ok):
    from server.providers import Blocked
    a, events, session = rig()
    retried = []
    session.send = lambda *_: (_ for _ in ()).throw(Blocked("refused"))
    session.retry_blocked = lambda: (retried.append(1), Turn("Hello."))[1]
    a.start("open whatsapp")
    ask = wait_for(events, "approval")
    assert "safety check" in ask["reason"] and not retried
    a.approve(ask["id"], ok)
    end = wait_for(events, "finished")
    assert (end["text"] == "Hello.") is ok and bool(retried) is ok


def test_approve_all_covers_plan_and_steps_until_new_conversation(rig):
    a, events, session = rig(PLAN, CLICK, Turn("Sent."), PLAN, talk=True)
    a.set_approve_all(True)
    a.start("message Eric")
    assert wait_for(events, "finished")["outcome"] == "done"
    kinds = [e["type"] for e in events]
    assert FakeDesktop.done == ["click"] and "auto_approved" in kinds and "plan_shown" in kinds
    assert "approval" not in kinds and "plan" not in kinds
    a.new_conversation()
    assert not a.approve_all


def test_approve_all_does_not_answer_for_gemini(rig):
    confirm = {"intent": "Pay", "safety_decision": {"decision": "require_confirmation", "explanation": "Payment"}}
    a, events, _ = rig(Turn(calls=[Call("1", "click", confirm)]), talk=True)
    a.set_approve_all(True)
    a.agreed = True
    a.talk_first = False
    a.start("pay")
    assert wait_for(events, "approval")["reason"] == "Payment" and FakeDesktop.done == []
    a.stop()
    wait_for(events, "finished")


def test_approve_all_does_not_answer_a_blocked_request(rig):
    from server.providers import Blocked
    a, events, session = rig()
    session.send = lambda *_: (_ for _ in ()).throw(Blocked("refused"))
    session.retry_blocked = lambda: Turn("no")
    a.set_approve_all(True)
    a.start("x")
    assert wait_for(events, "approval")["can_approve_all"] is False
    a.stop()
    wait_for(events, "finished")
