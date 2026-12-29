"""Windows-only window behaviour that Qt does not cover."""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
user32.GetWindow.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
GWL_EXSTYLE, NOACTIVATE, TOOLWINDOW = -20, 0x08000000, 0x80
WM_HOTKEY = 0x0312


def hide_from_screenshots(hwnd: int) -> bool:
    """Keep the bar out of what the AI sees (and out of the user's own screenshots)."""
    return bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), 0x11))


def set_no_activate(hwnd: int, on: bool) -> None:
    """While Lucky AI works, clicking Stop or Approve must not take the keyboard from the app."""
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | NOACTIVATE if on else style & ~NOACTIVATE)


def focus_window_behind(hwnd: int) -> None:
    window = user32.GetWindow(hwnd, 2)
    while window:
        cloaked = ctypes.c_int()
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(window), 14, ctypes.byref(cloaked), 4)
        style = user32.GetWindowLongPtrW(window, GWL_EXSTYLE)
        if (user32.IsWindowVisible(wintypes.HWND(window)) and not cloaked.value
                and not style & (TOOLWINDOW | NOACTIVATE)
                and user32.GetWindowTextLengthW(wintypes.HWND(window))
                and not user32.IsIconic(wintypes.HWND(window))):
            user32.SetForegroundWindow(wintypes.HWND(window))
            return
        window = user32.GetWindow(window, 2)


def register_toggle(hwnd: int) -> bool:
    return bool(user32.RegisterHotKey(wintypes.HWND(hwnd), 1, 0x1 | 0x2 | 0x4000, 0x20))


def is_hotkey(message) -> bool:
    return wintypes.MSG.from_address(int(message)).message == WM_HOTKEY
