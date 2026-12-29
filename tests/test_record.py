import json

from server import history, record
from tests.test_agent import call, rig, FakeDesktop, SAFE  # noqa: F401
from server.providers import Turn


def test_letters_are_never_named():
    assert record.shortcut(ord("A"), set()) == "" and record.shortcut(ord("A"), {"shift"}) == ""
    assert record.shortcut(ord("S"), {"ctrl"}) == "ctrl+s" and record.shortcut(0x0D, set()) == "enter"
    assert record.shortcut(ord("E"), {"ctrl", "alt"}) == ""  # types a special letter on many keyboards
    assert record.shortcut(0x11, {"ctrl"}) is None


def test_only_the_new_text_is_kept():
    assert record.typed("", "Hello") == "Hello"
    assert record.typed("Dear , bye", "Dear Ann, bye") == "Ann"
    assert record.typed("abc", "abcdef") == "def"
    assert record.typed("same", "same") == ""


def test_a_draft_survives_a_useless_ai_answer():
    assert record.draft(lambda *_: "no idea", ["In A: click"])["steps"] == ["In A: click"]
    good = record.draft(lambda *_: json.dumps({"name": "Greet", "command": "Greet [person]", "steps": ["In A: type [person]"],
                                               "parts": [{"title": "Greeted", "done_when": "It says hello"}, "x"]}), ["x"])
    assert good["name"] == "Greet" and good["parts"] == [{"title": "Greeted", "done_when": "It says hello"}]


def test_a_lesson_is_repeated_with_new_words(rig):  # noqa: F811
    FakeDesktop.target = SAFE
    history.save_task("Greet", "Greet [person]", {"kind": "large", "screen": True, "shown": ["In A: type [person]", "In A: click \"Go\""],
                                                  "parts": [{"title": "[person] is greeted", "done_when": "It says hello [person]"}]})
    r = rig([], call(intent="Open"), Turn("Greeted."))
    saved = history.rows("saved")[0]
    r.agent.run_saved(saved, {})
    assert r.wait("blanks")["blanks"] == ["person"]
    r.agent.run_saved(saved, {"person": "Ann"})
    r.agent.agree(r.wait("plan")["id"])
    assert r.wait("finished")["outcome"] == "done"
    assert '1. In A: type Ann' in r.sessions[0].sent[0] and "Ann is greeted" in r.sessions[0].sent[0]
