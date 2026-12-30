"""Windows power and session state: keep the PC awake while working, and notice when the screen is locked."""
import ctypes
import logging
import threading
from ctypes import wintypes

log = logging.getLogger("lucky_ai.power")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

kernel32.SetThreadExecutionState.argtypes = (wintypes.DWORD,)
kernel32.SetThreadExecutionState.restype = wintypes.DWORD
user32.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = (wintypes.HANDLE,)
user32.CloseDesktop.restype = wintypes.BOOL

_lock = threading.Lock()
_holders = 0


def acquire(display: bool = False) -> None:
    """Prevent Windows from sleeping while a task is running."""
    global _holders
    with _lock:
        _holders += 1
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | (ES_DISPLAY_REQUIRED if display else 0)
        try:
            kernel32.SetThreadExecutionState(flags)
        except OSError:
            pass


def release() -> None:
    """Allow Windows to sleep normally once no tasks are running."""
    global _holders
    with _lock:
        _holders = max(0, _holders - 1)
        if _holders == 0:
            try:
                kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except OSError:
                pass


def is_screen_locked() -> bool:
    """True when the interactive Windows desktop is locked or on the UAC/login screen."""
    try:
        desktop = user32.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS
        if not desktop:
            return True
        user32.CloseDesktop(desktop)
        return False
    except OSError:
        return False
