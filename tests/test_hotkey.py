import ctypes
import time
from ctypes import wintypes

from server import hotkey

KEY, NUMBER = "ctrl+alt+shift+f9", 77


def test_a_key_held_by_a_closing_program_is_taken_when_free():
    user32 = ctypes.WinDLL("user32")
    mods, code = hotkey.parse(KEY)
    assert user32.RegisterHotKey(None, NUMBER, mods, code)
    got = []
    try:
        hotkey.listen({KEY: lambda: got.append(1)})
        time.sleep(0.2)
        ctypes.windll.user32.PostThreadMessageW(wintypes.DWORD(hotkey._thread_id), hotkey.WM_HOTKEY, 1, 0)
        time.sleep(0.2)
        assert not got
    finally:
        user32.UnregisterHotKey(None, NUMBER)
    try:
        time.sleep(hotkey.RETRY_MS / 1000 + 0.6)
        assert not user32.RegisterHotKey(None, NUMBER, mods, code)  # Lucky AI holds it now
        ctypes.windll.user32.PostThreadMessageW(wintypes.DWORD(hotkey._thread_id), hotkey.WM_HOTKEY, 1, 0)
        time.sleep(0.2)
        assert got == [1]
    finally:
        user32.UnregisterHotKey(None, NUMBER)
        hotkey.listen({})
