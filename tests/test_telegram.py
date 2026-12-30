"""The Telegram bot against a pretend Telegram. No internet, no real bot."""
import json
import logging
import time

import httpx
import pytest

from server import config, telegram
from server.agent import Agent
from server.providers import Turn
from server.tools import ToolError
from server.tools.phone import send_to_phone
from server.win.uia import Element
from tests.test_agent import CLICK, OK, FakeDesktop, plan, rig  # noqa: F401

TOKEN = "123456789:" + "A" * 35
ME, STRANGER = 111, 666


class Pretend:
    """Answers like api.telegram.org and remembers what was sent."""

    def __init__(self):
        self.updates, self.sent, self.number, self.fail, self.webhook = [], [], 0, {}, ""

    def __call__(self, request):
        method = request.url.path.rsplit("/", 1)[-1]
        if "/file/" in request.url.path:
            return httpx.Response(200, content=b"photo")
        kind = request.headers.get("content-type", "")
        body = json.loads(request.content) if kind.startswith("application/json") else {"raw": request.content}
        if method in self.fail:
            code, more = self.fail.pop(method)
            return httpx.Response(code, json={"ok": False, "description": "no", **more})
        if method == "getUpdates":
            found = [u for u in self.updates if u["update_id"] >= body["offset"]]
            if not found:
                time.sleep(0.02)
            result = found
        elif method == "getMe":
            result = {"username": "my_lucky_bot"}
        elif method == "getWebhookInfo":
            result = {"url": self.webhook}
        elif method == "getFile":
            result = {"file_path": "photos/file_1.jpg"}
        else:
            self.number += 1
            self.sent.append((method, {**body, "message_id": self.number}))
            result = {"message_id": self.number}
        return httpx.Response(200, json={"ok": True, "result": result})

    def write(self, text="", sender=ME, kind="private", age=0, **more):
        self.updates.append({"update_id": len(self.updates) + 1, "message": {
            "from": {"id": sender, "first_name": "Ann"}, "chat": {"id": sender, "type": kind}, "date": time.time() - age, "text": text, **more}})

    def press(self, data, sender=ME):
        self.updates.append({"update_id": len(self.updates) + 1, "callback_query": {
            "id": "1", "from": {"id": sender}, "message": {"chat": {"id": sender, "type": "private"}}, "data": data}})

    def wait(self, words, method="sendMessage", seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for name, body in list(self.sent):
                if name == method and words in str(body.get("text", body.get("raw", ""))):
                    return body
            time.sleep(0.01)
        raise AssertionError(f"not sent: {words!r}. Sent: {[(m, str(b.get('text'))[:80]) for m, b in self.sent]}")


def data_of(message, label):
    return next(b["callback_data"] for row in message["reply_markup"]["inline_keyboard"] for b in row if b["text"] == label)


@pytest.fixture
def phone(rig, monkeypatch):  # noqa: F811
    monkeypatch.setattr(telegram, "EDIT_EVERY", 0.05)
    keys = {}
    monkeypatch.setattr(config, "get_key", lambda name: keys.get(name, "" if name == "telegram" else "k"))
    monkeypatch.setattr(config, "set_key", keys.__setitem__)
    bots = []

    def build(brain=(), *turns, link=True):
        r, web = rig(list(brain), *turns), Pretend()
        bot = telegram.Bot(r.agent, transport=httpx.MockTransport(web))
        r.agent.telegram, inner = bot, r.agent.emit

        def emit(e):
            bot.event(e)
            for one in bot.for_pc(e):
                inner(one)
        r.agent.emit = emit
        bots.append(bot)
        assert bot.use(TOKEN) == ""
        if link:
            web.write("/start " + bot.status()["code"])
            web.wait("only listens to you")
        return r, bot, web
    yield build
    for bot in bots:
        bot.stop()


def test_only_the_code_links_and_only_once(phone):
    r, bot, web = phone(link=False)
    code = bot.status()["code"]
    assert bot.status()["link"].endswith(code)
    web.write("/start WRONG", sender=STRANGER)
    web.write(code, sender=STRANGER, kind="group")
    web.write("delete everything", sender=STRANGER)
    time.sleep(0.3)
    assert [m for m, _ in web.sent] == ["setMyCommands"] and not r.agent.jobs and not bot.linked()
    web.write(code.lower())
    web.wait("only listens to you")
    web.write("/start " + code, sender=STRANGER)
    time.sleep(0.2)
    assert telegram.saved()["user"] == ME and bot.status()["code"] == "" and bot.status()["linked"] == "Ann"


def test_an_old_code_is_worth_nothing(phone):
    _, bot, web = phone(link=False)
    code = bot.status()["code"]
    bot.code_until = time.time() - 1
    web.write(code)
    time.sleep(0.2)
    assert not bot.linked() and bot.status()["code"] != code


def test_there_is_always_a_code_until_a_phone_is_linked(phone):
    _, bot, web = phone(link=False)
    first = bot.status()["code"]
    assert bot.use(TOKEN) == ""  # connected a second time
    second = bot.status()["code"]
    assert len(second) == 10 and second != first
    web.write(second)
    web.wait("only listens to you")
    bot.forget()
    assert len(bot.status()["code"]) == 10


def test_a_stranger_can_do_nothing(phone):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    r, bot, web = phone([plan("One")], CLICK)
    web.write("do it")
    asked = web.wait("May I do this?")
    before = len(web.sent)
    web.press(data_of(asked, "Allow"), sender=STRANGER)
    web.write("stop", sender=STRANGER)
    web.write("/screen", sender=STRANGER)
    time.sleep(0.3)
    assert not FakeDesktop.done and r.job.pending and not [m for m, _ in web.sent[before:] if m in ("sendPhoto", "answerCallbackQuery")]


def test_a_task_from_the_phone_with_an_approval(phone):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    r, bot, web = phone([plan("One")], CLICK, Turn("It is deleted."))
    web.write("delete it")
    asked = web.wait("May I do this?")
    assert not FakeDesktop.done
    web.write("yes")  # a word alone never approves
    web.wait("Please press a button")
    assert not FakeDesktop.done
    web.press(data_of(asked, "Allow"))
    web.wait("✅ It is deleted.")
    assert FakeDesktop.done == ["click"]
    assert any(m == "editMessageReplyMarkup" for m, _ in web.sent)  # the buttons are gone


def test_not_allowed_means_not_done(phone):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    _, _, web = phone([plan("One")], CLICK)
    web.write("delete it")
    web.press(data_of(web.wait("May I do this?"), "Don't allow"))
    web.wait("Cancelled. That step was not done.")
    assert not FakeDesktop.done


def test_an_old_button_never_approves_something_new(phone):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    r, _, web = phone([plan("One"), plan("Two")], CLICK, CLICK)
    web.write("first")
    old = data_of(web.wait("May I do this?"), "Allow")
    web.write("/stop")
    web.wait("⏹")
    web.sent.clear()
    web.write("second")
    web.wait("May I do this?")
    web.press(old)
    web.wait("This question is closed.", "answerCallbackQuery")
    assert not FakeDesktop.done and r.job.pending


def test_the_plan_waits_for_start(phone):
    r, _, web = phone([plan("One", "Two", kind="large")], lambda: time.sleep(0.4) or Turn("a"), Turn("b"))
    web.write("a big job")
    asked = web.wait("1. One\n2. Two")
    assert not r.sessions
    web.press(data_of(asked, "Start"))
    web.wait("2 of 2 done")
    last = [b["text"] for m, b in web.sent if m == "editMessageText"][-1]
    assert "✅ One" in last and "✅ Two" in last


def test_a_chat_on_the_phone_stays_on_the_phone(phone):
    r, bot, web = phone(['{"kind": "chat", "reply": "Hello Ann!"}'])
    r.events.clear()
    web.write("hi")
    web.wait("Hello Ann!")
    time.sleep(0.2)
    assert {e["type"] for e in r.events} <= {"today"} and not bot.quiet


def test_a_phone_task_shows_on_the_pc_when_it_starts_to_work(phone):
    r, bot, web = phone([plan("One", "Two", kind="large")], Turn("a"), Turn("b"))
    r.events.clear()
    web.write("a big job")
    asked = web.wait("1. One\n2. Two")
    time.sleep(0.2)
    state = r.agent.snapshot()
    assert not r.events and not state["tasks"] and not state["pending"] and not state["running"]
    web.press(data_of(asked, "Start"))
    web.wait("2 of 2 done")
    kinds = [e["type"] for e in r.events]
    assert kinds[:2] == ["started", "task"] and kinds.count("started") == 1 and kinds[-1] == "finished"
    assert r.events[0]["text"] == "a big job" and r.events[1]["view"]["state"] == "working"


def test_a_plan_of_an_unlinked_phone_moves_to_the_pc(phone):
    r, bot, web = phone([plan("One", "Two", kind="large")])
    web.write("a big job")
    web.wait("1. One\n2. Two")
    bot.forget()
    assert r.events[-1]["type"] == "state" and r.events[-1]["pending"]["type"] == "plan"


def test_a_task_from_the_pc_asks_on_the_phone_only_later(phone, monkeypatch):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    monkeypatch.setattr(telegram, "LATE", 0.6)
    r, _, web = phone([plan("One")], CLICK, Turn("ok"))
    r.agent.start("from the pc")
    r.wait("approval")
    time.sleep(0.2)
    assert not any("May I" in str(b.get("text")) for _, b in web.sent)
    web.press(data_of(web.wait("May I do this?"), "Allow"))
    r.wait("finished")
    assert FakeDesktop.done == ["click"]


def test_messages_from_while_it_was_off_are_not_carried_out(phone):
    r, bot, web = phone([plan("One")])
    bot.stop()
    web.write("send the money", age=3600)
    bot.start()
    web.wait("I was off, so I did not do your last message")
    assert not r.agent.jobs


def test_a_file_from_the_phone_reaches_the_task(phone):
    r, _, web = phone([plan("One")], Turn("ok"))
    web.write(document={"file_id": "x", "file_name": r"..\..\evil<1>.txt", "file_size": 5})
    web.wait("What should I do with it?")
    web.write("read it")
    web.wait("✅ ok")
    folder = config.tasks_folder().parent / "From Telegram"
    assert [p.name for p in folder.iterdir()] == ["evil_1_.txt"]
    assert "evil_1_.txt" in r.questions[0][1]


def test_files_go_to_the_phone_but_never_lucky_ais_own(phone, tmp_path):
    r, bot, web = phone()
    file = tmp_path / "Costs.xlsx"
    file.write_text("x")
    job = type("J", (), {"agent": r.agent})()
    send_to_phone(job, {"path": str(file)})
    web.wait("Costs.xlsx", "sendDocument")
    with pytest.raises(ToolError):
        send_to_phone(job, {"path": str(config.DATA / "telegram.json")})
    bot.forget()
    with pytest.raises(ToolError, match="not linked"):
        send_to_phone(job, {"path": str(file)})


def test_a_wrong_token_or_a_used_bot_is_refused(rig, monkeypatch):  # noqa: F811
    web = Pretend()
    bot = telegram.Bot(rig([]).agent, transport=httpx.MockTransport(web))
    assert "BotFather" in bot.use("hello")
    web.fail["getMe"] = (401, {})
    assert "does not accept" in bot.use(TOKEN)
    web.webhook = "https://other.example"
    assert "Another program" in bot.use(TOKEN)
    assert not bot.on and not telegram.saved()


def test_too_many_messages_are_sent_again_and_the_token_is_never_logged(phone, caplog):
    caplog.set_level(logging.DEBUG)
    _, bot, web = phone()
    web.fail["sendMessage"] = (429, {"parameters": {"retry_after": 0}})
    bot.say("important")
    web.wait("important", seconds=8)
    assert TOKEN not in "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("lucky"))
    assert TOKEN not in "".join(p.read_text(encoding="utf-8") for p in config.DATA.glob("*.json"))
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_long_answers_are_cut_between_words():
    text = "word " * 2000
    found = telegram.pieces(text)
    assert all(len(p) <= 3900 for p in found) and " ".join(found).split() == text.split()


def test_allow_all_from_a_button_covers_the_rest_of_the_session(phone):
    FakeDesktop.target = Element("Delete", "ButtonControl")
    r, _, web = phone([plan("One"), OK, plan("Two", "Three", kind="large"), OK, OK, OK], CLICK, Turn("First."), CLICK, Turn("a"), Turn("b"))
    web.write("first")
    web.press(data_of(web.wait("May I do this?"), "Allow all in this session"))
    web.wait("Allow all is on")
    web.wait("First.")
    web.sent.clear()
    web.write("second")  # neither its plan nor its step asks
    web.wait("2 of 2 done")
    assert FakeDesktop.done == ["click", "click"] and not any("May I" in str(b.get("text")) for _, b in web.sent)
    web.write("/ask")
    web.wait("I ask you again")
    assert not r.agent.approve_all


def test_allow_all_starts_a_waiting_plan_but_never_a_serious_step(phone):
    FakeDesktop.target = Element("Pay now", "ButtonControl")
    r, _, web = phone([plan("One", "Two", kind="large")], CLICK)
    web.write("pay it")
    web.wait("1. One\n2. Two")
    web.write("Confirm all in this session")
    asked = web.wait("Serious step")
    labels = [b["text"] for row in asked["reply_markup"]["inline_keyboard"] for b in row]
    assert "Allow all in this session" not in labels and not FakeDesktop.done
    web.write("/allowall")
    web.press(f"ok:{r.job.pending['id']}:all")  # a made-up button does not help either
    time.sleep(0.3)
    assert r.job.pending and not FakeDesktop.done


def test_a_stranger_cannot_allow_all(phone):
    r, _, web = phone()
    web.write("/allowall", sender=STRANGER)
    time.sleep(0.2)
    assert not r.agent.approve_all
