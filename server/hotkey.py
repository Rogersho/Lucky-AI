"""The stop and pause keys. They work from anywhere, even if Lucky AI's window has frozen."""
import ctypes
import logging
import re
import threading
from ctypes import wintypes

MODS, NOREPEAT, WM_HOTKEY, WM_QUIT = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4}, 0x4000, 0x0312, 0x0012
log = logging.getLogger("lucky_ai")
_thread: threading.Thread | None = None
_thread_id = 0
WM_TIMER, RETRY_MS = 0x0113, 1000


def parse(text: str) -> tuple[int, int] | None:
    """'ctrl+alt+x' -> (modifiers, key code). At least one of ctrl and alt, so normal typing never triggers it."""
    *mods, key = [p.strip().lower() for p in text.split("+")] or [""]
    if not set(mods) & {"ctrl", "alt"} or not set(mods) <= set(MODS):
        return None
    if re.fullmatch(r"[a-z0-9]", key):
        code = ord(key.upper())
    elif match := re.fullmatch(r"f([1-9]|1[0-2])", key):
        code = 0x6F + int(match[1])
    else:
        return None
    return sum(MODS[m] for m in set(mods)), code


def listen(keys: dict) -> None:
    """keys: {'ctrl+alt+x': function}. Calling it again replaces the old keys."""
    global _thread
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    if _thread and _thread.is_alive():
        user32.PostThreadMessageW(_thread_id, WM_QUIT, 0, 0)
        _thread.join(2)
    ready = threading.Event()

    def loop():
        global _thread_id
        _thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        calls, missing = {}, dict(enumerate(keys.items(), 1))

        def register():
            for number, (text, call) in list(missing.items()):
                parsed = parse(text)
                if parsed and user32.RegisterHotKey(None, number, parsed[0] | NOREPEAT, parsed[1]):
                    calls[number] = call
                    del missing[number]
        register()
        for text, _ in missing.values():
            log.error("The key %s is already used by another app. Trying again until it is free.", text)
        # A Lucky AI that is just closing may still hold the keys for a moment.
        timer = user32.SetTimer(None, 0, RETRY_MS, None) if missing else 0
        ready.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_TIMER and timer:
                register()
                if not missing:
                    user32.KillTimer(None, timer)
                    timer = 0
                    log.info("The stop and pause keys work now.")
            if message.message == WM_HOTKEY and message.wParam in calls:
                try:
                    calls[message.wParam]()
                except Exception as error:
                    log.warning("Hotkey handler failed: %s", type(error).__name__)
        for number in calls:
            user32.UnregisterHotKey(None, number)
    _thread = threading.Thread(target=loop, daemon=True)
    _thread.start()
    ready.wait(2)
