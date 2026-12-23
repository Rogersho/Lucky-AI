import pytest

from server.safety import Context, approval_reason
from server.win.uia import Element


def btn(name): return Element(name, "ButtonControl")
def ask(name, args, keys=(), **ctx): return approval_reason(name, args, list(keys), Context(**ctx))


@pytest.mark.parametrize("label", ["Send", "Delete", "Place order", "Pay now", "Envoyer", "Ohereza", "Yes", "Don't save"])
def test_risky_buttons_ask(label):
    assert ask("click", {"intent": "continue"}, target=btn(label))


@pytest.mark.parametrize("label", ["Search", "New chat", "Sort order", "Settings", "Close"])
def test_plain_buttons_do_not_ask(label):
    assert not ask("click", {"intent": "Open it"}, target=btn(label))


def test_chat_preview_text_is_not_a_button():
    assert not ask("click", {"intent": "Open the chat with Eric"},
                   target=Element("Eric: please send me the file", "ListItemControl"))


def test_unlabelled_send_icon_uses_intent():
    assert ask("click", {"intent": "Click the arrow to send the message"}, target=Element("", "PaneControl"))
    assert ask("click", {"intent": "Click the send icon"}, target=btn("icon-3"))


def test_enter_in_chat_asks_but_not_in_chat_search():
    ctx = dict(process="chrome.exe", title="WhatsApp - Google Chrome")
    assert ask("type", {"text": "hi", "press_enter": True}, focus=Element("Type a message", "EditControl"), **ctx)
    assert ask("press_key", {}, ["enter"], focus=Element("Type a message", "EditControl"), **ctx)
    assert not ask("press_key", {}, ["enter"], focus=Element("Search or start new chat", "EditControl"), **ctx)
    assert not ask("type", {"text": "hi"}, focus=Element("Type a message", "EditControl"), **ctx)


def test_enter_elsewhere():
    assert not ask("press_key", {}, ["enter"], process="winword.exe", title="Document1 - Word")
    assert not ask("type", {"text": "x.com", "press_enter": True}, process="chrome.exe", title="New Tab",
                   focus=Element("Address and search bar", "EditControl"))
    assert ask("type", {"text": "dir", "press_enter": True}, process="windowsterminal.exe")
    assert ask("type", {"text": "dir\n"}, process="cmd.exe")


def test_enter_in_unknown_apps_asks():
    for app in ("claude.exe", "some-new-app.exe"):
        for name, args, keys in (("type", {"text": "hi", "press_enter": True}, []), ("press_key", {}, ["enter"])):
            assert ask(name, args, keys, process=app, title="App", focus=Element("Prompt", "EditControl"))
    assert not ask("press_key", {}, ["enter"], process="notepad.exe")


def test_held_modifier_counts():
    assert ask("press_key", {}, ["enter"], process="winword.exe", held=frozenset({"ctrl"}))


def test_delete_only_asks_where_it_removes_files_or_mail():
    assert ask("press_key", {}, ["delete"], process="explorer.exe")
    assert not ask("press_key", {}, ["delete"], process="excel.exe")


def test_provider_safety_decision_always_asks():
    assert ask("move", {"safety_decision": {"decision": "require_confirmation", "explanation": "Check"}}) == "Check"
