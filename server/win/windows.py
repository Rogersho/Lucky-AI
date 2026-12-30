"""Finds and switches to windows and browser tabs that are already open."""
import ctypes
import re
import time
from ctypes import wintypes
from dataclasses import dataclass
from urllib.parse import urlparse

import uiautomation as auto

from .. import private
from . import input as inp
from .screen import _process_name, foreground

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
PRIVATE = re.compile(r"incognito|inprivate|private browsing", re.I)
LUCKY_BROWSER = "the separate Lucky AI browser, not the user's own"
OWN = {"python.exe", "pythonw.exe", "luckyai.exe", LUCKY_BROWSER}
own_browser = 0  # the process of that browser, so it is never taken for the user's own Chrome
# "the WhatsApp tab in Chrome" means the tab called WhatsApp
FILLER = re.compile(r"\b(the|my|a|an|open|browser|tab|window|page|in|on|of|google chrome|chrome|microsoft edge|edge|firefox)\b|[-–—()\"']", re.I)
# Parts of titles that say nothing about which window is meant
GENERIC = re.compile(r"(google |microsoft\W*)?(chrome|edge)|(mozilla )?firefox|inbox|personal|home|new tab|settings|untitled", re.I)
OWN_TITLES = ("Program Manager", "Lucky AI", "Lucky AI settings")


@dataclass(frozen=True)
class Open:
    title: str
    hwnd: int
    process: str
    tab: bool = False
    control: object = None


def all_windows() -> list[Open]:
    """Visible top-level windows, front to back."""
    found = []

    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(wintypes.HWND(hwnd), title, 300)
        cloaked = ctypes.c_int()
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        style = user32.GetWindowLongW(wintypes.HWND(hwnd), -20)
        if (title.value and user32.IsWindowVisible(wintypes.HWND(hwnd)) and not cloaked.value
                and not style & 0x80 and title.value not in OWN_TITLES):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            found.append(Open(title.value, hwnd, LUCKY_BROWSER if own_browser and pid.value == own_browser else _process_name(hwnd)))
        return True
    user32.EnumWindows(ENUM(visit), 0)
    return [w for w in found if w.process != "luckyai.exe"]


def hidden(window: Open) -> bool:
    return bool(PRIVATE.search(window.title)) or private.is_private(window.title, window.process)


def windows() -> list[Open]:
    """The windows Lucky AI may know about. Private browsing and the user's private apps are left out."""
    return [w for w in all_windows() if not hidden(w)]


def tabs(window: Open, budget=2.0) -> list[Open]:
    """Browser tabs. Page content is skipped, because pages can contain things that look like tabs."""
    found, deadline = [], time.monotonic() + budget

    def walk(control, depth):
        for child in control.GetChildren():
            if time.monotonic() > deadline:
                return
            kind = child.ControlTypeName
            if kind == "TabItemControl":
                if child.Name:
                    found.append(Open(child.Name, window.hwnd, window.process, True, child))
            elif kind != "DocumentControl" and depth < 14:
                walk(child, depth + 1)
    try:
        walk(auto.ControlFromHandle(window.hwnd), 0)
    except Exception:  # the browser can close or refuse automation meanwhile
        pass
    return found


def everything() -> list[Open]:
    items = []
    for window in windows():
        items.append(window)
        if window.process in BROWSERS:
            items += [t for t in tabs(window) if not hidden(t)]
    return items


def describe(items: list[Open]) -> str:
    lines = []
    for i in items[:60]:
        lines.append(f"  - browser tab: {i.title[:120]}" if i.tab else f"- window: {i.title[:120]} ({i.process})")
    return "\n".join(lines)


def app_part(title: str) -> str:
    """'Budget - Excel' -> 'excel'. The program name is the last part of most window titles."""
    return re.split(r"\s[-–—]\s", title)[-1].strip().lower()


def match_app(name: str, items: list[Open]) -> Open | None:
    wanted = name.strip().lower()
    if not wanted:
        return None
    for i in items:
        if not i.tab and i.process not in OWN:
            part = app_part(i.title)
            if wanted == part or re.search(rf"\b{re.escape(wanted)}\b", part) \
                    or wanted.replace(" ", "") == i.process.removesuffix(".exe"):
                return i
    return None


def match_site(url: str, items: list[Open]) -> Open | None:
    host = (urlparse(url if "://" in url else "https://" + url).hostname or "").split(".")
    name = host[-2] if len(host) > 1 else ""
    if len(host) > 2 and len(name) <= 3:  # example.co.uk
        name = host[-3]
    if len(name) < 4:  # names like "x" match too many titles
        return None
    # For mail.google.com and similar, the first part says which product it is.
    if name in ("google", "microsoft", "live", "office", "yahoo") and len(host) > 2 and host[0] != "www":
        name = {"mail": "gmail"}.get(host[0], host[0])
    pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
    return next((i for i in items if i.tab and pattern.search(i.title)), None)


def match_name(name: str, items: list[Open]) -> Open | None:
    wanted = name.strip().lower()
    items = [i for i in items if i.process != LUCKY_BROWSER]
    exact = [i for i in items if i.title.lower() == wanted]
    partial = [i for i in items if wanted and wanted in i.title.lower()]
    # A tab is more specific than the window that contains it.
    ranked = exact or sorted(partial, key=lambda i: (not i.tab, len(i.title)))
    if ranked:
        return ranked[0]
    core = " ".join(FILLER.sub(" ", wanted).split())
    if core and core != wanted and (found := match_name(core, items)):
        return found
    return match_app(name, items)


def named_in(text: str, items: list[Open]) -> Open | None:
    """The open window or tab the user mentioned: 'check Gmail' fits 'Inbox (3) - me - Gmail'."""
    text, best, size = text.lower(), None, 3
    for item in items:
        if item.process == LUCKY_BROWSER:
            continue
        for name in re.split(r"\s[-–—|]\s", item.title.lower()):
            name = re.sub(r"^\(\d+\)\s*", "", name).strip()
            fits = len(name) > size or len(name) == size and best and item.tab and not best.tab
            if fits and not GENERIC.fullmatch(name) and re.search(rf"\b{re.escape(name)}\b", text):
                best, size = item, len(name)
    if best:
        return best
    for item in sorted(items, key=lambda i: not i.tab):  # 'WhatsApp' also means the tab 'WhatsApp Business'
        parts = [p.strip() for p in re.split(r"\s[-–—|]\s", item.title.lower())]
        parts = [p for p in parts if not GENERIC.fullmatch(p)]
        name = re.sub(r"^\(\d+\)\s*", "", parts[-1]).split() if parts and item.process != LUCKY_BROWSER else []
        if 1 < len(name) < 4 and len(name[0]) > 4 and not GENERIC.fullmatch(name[0]) \
                and re.search(rf"\b{re.escape(name[0])}\b", text):
            return item
    return None


def bring_to_front(hwnd: int) -> bool:
    if user32.IsIconic(wintypes.HWND(hwnd)):
        user32.ShowWindow(wintypes.HWND(hwnd), 9)
    for _ in range(3):
        if foreground().hwnd == hwnd:
            return True
        # Windows only lets the program with the latest input change the active window.
        inp._send(inp._key_input(vk=0xE8), inp._key_input(vk=0xE8, flags=inp.KEYUP))
        user32.SetForegroundWindow(wintypes.HWND(hwnd))
        time.sleep(0.25)
    return foreground().hwnd == hwnd
