"""Fewer and shorter waits: stuck answers, going straight to the app, and pages that load."""
import threading
import time
from types import SimpleNamespace as NS

import pytest

from server import job as job_module
from server.providers import race
from server.providers.gemini import GeminiSession
from server.providers import Turn
from server.win import screen, windows
from tests.test_agent import FakeDesktop, plan, rig  # noqa: F401


class Busy(Exception):
    pass


class Limit(Exception):
    status_code = 429


def busy(error):
    return isinstance(error, Busy)


def script(*steps):
    """Each request takes some seconds, then answers or fails."""
    left, lock = list(enumerate(steps)), threading.Lock()

    def ask():
        with lock:
            number, (seconds, error) = left.pop(0)
        time.sleep(seconds)
        if error:
            raise error
        return number
    return ask


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(race, "ASK_AGAIN", (0.25, 1))


def test_a_quick_answer_is_asked_for_once():
    assert race.first(script((0.01, None)), busy) == (0, 1)


def test_a_stuck_answer_is_overtaken_and_the_late_one_is_handed_over():
    late = []
    begin = time.monotonic()
    assert race.first(script((1, None), (0.05, None)), busy, late.append) == (1, 2)
    assert time.monotonic() - begin < 0.9
    time.sleep(1.1)
    assert late == [0]


def test_errors():
    assert race.first(script((0, Busy()), (0, None)), busy) == (1, 2)
    with pytest.raises(Busy):
        race.first(script((0, Busy()), (0, Busy()), (0, Busy())), busy)
    with pytest.raises(ValueError):
        race.first(script((0, ValueError())), busy)
    assert race.first(script((0.6, None), (0, Limit()), (0, Limit())), busy)[0] == 0  # the first is still on its way
    with pytest.raises(Limit):
        race.first(script((0, Limit())), busy)


def test_after_stop_nothing_more_is_asked():
    assert race.first(script((0.4, None)), busy, stopped=lambda: True) == (0, 1)


def test_late_gemini_answers_are_deleted_too():
    waits, deleted, lock = [0.7, 0.0, 0.0], [], threading.Lock()

    def create(**k):
        with lock:
            number, seconds = 3 - len(waits), waits.pop(0)
        time.sleep(seconds)
        used.append(k.get("previous_interaction_id"))
        return NS(id=f"i{number}", steps=[NS(type="model_output", content=[NS(type="text", text="ok")])],
                  usage=NS(total_input_tokens=100, total_output_tokens=5, total_thought_tokens=0))
    used = []
    s = GeminiSession({"model": "g"}, "k", NS(interactions=NS(create=create, delete=lambda i, **k: deleted.append(i))))
    assert s.send("hi", None).tokens == (200, 5)  # both requests are paid for
    time.sleep(0.8)
    s.send("next", None)
    assert used[-1] == "i1"  # the conversation goes on from the chosen answer
    s.close()
    assert sorted(deleted) == ["i0", "i1", "i2"]


def test_the_app_is_shown_before_the_ai_is_asked(rig, monkeypatch):  # noqa: F811
    tab = NS(title="Inbox - Gmail", process="chrome.exe", hwnd=5, tab=True)
    monkeypatch.setattr(job_module.windows, "match_name", lambda name, items: tab if name == "Gmail" else None)
    monkeypatch.setattr(job_module.windows, "everything", lambda: [])
    r = rig([plan("One", app="Gmail")], lambda: seen.extend(FakeDesktop.done) or Turn("done"))
    seen = []
    r.agent.start("check my mail")
    r.wait("finished")
    assert seen == ["switch_to"]


def test_it_waits_until_the_page_stops_changing(rig, monkeypatch):  # noqa: F811
    pictures = [b"a" * 100, b"z" * 100, b"m" * 100, b"m" * 100, b"m" * 100]
    monkeypatch.setattr(screen, "sketch", lambda: pictures.pop(0))
    monkeypatch.setattr(job_module, "SETTLE", 0.01)
    waited = []
    job = NS(pause_or_go=waited.append)
    job_module.Job.settle(job, True)
    assert waited == [0.01, 0.35, 0.35, 0.35] and len(pictures) == 1
    job_module.Job.settle(job, False)
    assert waited[4:] == [0.01]


def test_small_changes_do_not_count():
    still = bytes(1000)
    assert screen.same(still, bytes(997) + b"\xff" * 3) and not screen.same(still, bytes(900) + b"\xff" * 100)


def test_the_ai_gets_the_text_of_the_page_once(monkeypatch):
    front = screen.Window(5, "Inbox", "chrome.exe")
    monkeypatch.setattr(job_module.screen, "foreground", lambda: front)
    monkeypatch.setattr(job_module.uia, "page", lambda hwnd: "page")
    monkeypatch.setattr(job_module.uia, "visible_text", lambda hwnd, **k: "Eric: can you come?")
    monkeypatch.setattr(job_module.private, "is_private", lambda title, process="": title == "Bank")
    scanned = []
    job = NS(has_screen=True, read="", scan=scanned.append)
    read = lambda: job_module.Job.page_text(job)  # noqa: E731
    assert read() == "Eric: can you come?" == scanned[0] and read() == ""  # the same page is not sent twice
    job.read, front = "", screen.Window(5, "Bank", "chrome.exe")
    assert read() == ""


def test_the_window_the_user_names_is_found():
    def one(title, tab=False):
        return NS(title=title, process="chrome.exe", tab=tab)
    chrome, gmail = one("Rate limits - Personal - Microsoft Edge"), one("Inbox (3) - me - Gmail", True)
    chat, budget = one("(2) WhatsApp", True), one("Budget - Excel")
    items = [chrome, gmail, chat, budget]
    assert windows.named_in("Check the unread messages in gmail", items) is gmail
    assert windows.named_in("answer on WhatsApp", items) is chat
    assert windows.named_in("open the budget", items) is budget
    business = one("(4) WhatsApp Business", True)
    assert windows.named_in("send a polite message to Ann on whatsapp", [gmail, business, budget]) is business
    assert windows.GENERIC.fullmatch("Google Chrome") and windows.GENERIC.fullmatch("Microsoft Edge")
    assert windows.named_in("open my inbox in microsoft edge", items) is None and windows.named_in("excellent work", items) is None


def test_a_page_that_was_only_read_is_not_read_again(rig, monkeypatch):  # noqa: F811
    monkeypatch.setattr(job_module.Job, "page_text", lambda job: setattr(job, "read", "Eric: hi") or "Eric: hi")
    part = {"title": "Read", "done_when": "known", "role": "research"}
    r = rig([plan(part)], Turn("Eric wrote."))
    r.agent.start("any news?")
    r.wait("finished")
    assert len(r.questions) == 1  # only the plan
    r = rig([plan({**part, "role": "execute"})], Turn("Sent."))
    r.agent.start("write to Eric")
    r.wait("finished")
    assert len(r.questions) == 2  # real work is still checked
