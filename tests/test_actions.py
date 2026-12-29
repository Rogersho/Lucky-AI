"""Typing on the desktop. No real keyboard."""
from types import SimpleNamespace

import pytest

from server import actions
from server.safety import Context
from server.win.uia import Element


@pytest.fixture
def typed(monkeypatch):
    letters = []
    monkeypatch.setattr(actions.inp, "type_char", letters.append)
    monkeypatch.setattr(actions.screen, "foreground", lambda: SimpleNamespace(hwnd=7))
    monkeypatch.setattr(actions.uia, "focused_text", lambda: None)
    monkeypatch.setattr(actions, "LETTER", 0)
    return letters


def type_it(intent, text="abc", focus=Element("Name", "EditControl"), **more):
    desktop = actions.Desktop(lambda: None, lambda seconds: None)
    return desktop._do_type({"text": text, "intent": intent, **more}, None, Context("app.exe", "App", Element(), focus))


@pytest.mark.parametrize("intent, on_page", [
    ("Type abc into the Password field", False), ("Fill in the password", True), ("Enter the PIN", True)])
def test_a_password_is_refused_even_when_another_field_has_the_keyboard(typed, monkeypatch, intent, on_page):
    monkeypatch.setattr(actions.uia, "has_password", lambda hwnd: on_page)
    with pytest.raises(actions.ActionError, match="only typed by the user"):
        type_it(intent)
    assert typed == []


@pytest.mark.parametrize("intent", ["Type Ann into the Name field", "Write about password safety", "Pin the note"])
def test_other_text_is_typed(typed, monkeypatch, intent):
    monkeypatch.setattr(actions.uia, "has_password", lambda hwnd: False)
    type_it(intent)
    assert "".join(typed) == "abc"


@pytest.mark.parametrize("field, enter", [("abc", True), ("before a b\r\nc", True), ("ac", False), (None, True)])
def test_lost_letters_are_told_and_not_sent(typed, monkeypatch, field, enter):
    pressed = []
    monkeypatch.setattr(actions.uia, "focused_text", lambda: field)
    monkeypatch.setattr(actions.inp, "press", pressed.append)
    result = type_it("Write", press_enter=True)
    assert pressed == ([["enter"]] if enter else [])
    assert bool(result) != enter
