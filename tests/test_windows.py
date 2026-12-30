import pytest

from server.win import windows
from server.win.windows import Open, match_app, match_name, match_site

ITEMS = [
    Open("Word games - Google Chrome", 1, "chrome.exe"),
    Open("(3) WhatsApp", 1, "chrome.exe", True),
    Open("Word games", 1, "chrome.exe", True),
    Open("Inbox - Gmail", 1, "chrome.exe", True),
    Open("Budget - Excel", 2, "excel.exe"),
]


def title(item): return item and item.title


def test_open_apps_are_matched_by_program_not_document():
    assert title(match_app("Excel", ITEMS)) == "Budget - Excel"
    assert title(match_app("chrome", ITEMS)) == "Word games - Google Chrome"
    assert match_app("Word", ITEMS) is None


def test_open_sites_are_reused():
    assert title(match_site("https://web.whatsapp.com", ITEMS)) == "(3) WhatsApp"
    assert title(match_site("mail.google.com", ITEMS)) == "Inbox - Gmail"
    assert match_site("https://www.youtube.com", ITEMS) is None
    assert match_site("https://x.com", ITEMS) is None


def test_switch_prefers_the_tab():
    assert title(match_name("whatsapp", ITEMS)) == "(3) WhatsApp"


@pytest.mark.parametrize("name", ["WhatsApp tab", "WhatsApp - Google Chrome", "the WhatsApp tab in Chrome", "WhatsApp (Chrome)"])
def test_the_tab_is_found_however_the_ai_calls_it(name):
    assert title(match_name(name, ITEMS)) == "(3) WhatsApp"


def test_a_browser_name_alone_means_its_window():
    assert title(match_name("Google Chrome", ITEMS)) == "Word games - Google Chrome"
    assert match_name("the tab in Chrome that does not exist", [ITEMS[1]]) is None


def test_the_tab_is_found_in_another_window():
    front = Open("New Tab - Google Chrome", 9, "chrome.exe")
    assert match_name("WhatsApp", [front, Open("New Tab", 9, "chrome.exe", True), *ITEMS]).hwnd == 1


def test_lucky_ais_own_browser_is_never_taken_for_the_users():
    own = Open("WhatsApp - Google Chrome", 9, windows.LUCKY_BROWSER)
    assert match_name("WhatsApp", [own, *ITEMS]).hwnd == 1
    assert match_name("WhatsApp", [own]) is None and match_app("chrome", [own]) is None


def test_only_browser_open_starts_the_separate_browser(monkeypatch):
    from server.tools import ToolError, browser
    monkeypatch.setattr(browser.BROWSER, "find", lambda: False)
    monkeypatch.setattr(browser.BROWSER, "start", lambda: pytest.fail("it was started"))
    for tool, args in ((browser.browser_tab, {"action": "switch", "name": "WhatsApp"}), (browser.browser_read, {})):
        with pytest.raises(ToolError, match="switch_to"):
            tool(None, args)
    assert browser._describe(None, 1) == {}
