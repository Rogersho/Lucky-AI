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
