"""Ctrl+Alt+X stops Lucky AI from anywhere, even if the floating bar has frozen."""
import ctypes
import logging
import threading
from ctypes import wintypes

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x0312


def listen(callback) -> None:
    def loop():
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("X")):
            logging.getLogger("lucky_ai").error("Ctrl+Alt+X is already used by another app.")
            return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                callback()
    threading.Thread(target=loop, daemon=True).start()
