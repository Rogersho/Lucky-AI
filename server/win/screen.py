"""Screenshots and window lookups. All coordinates are physical pixels."""
import ctypes
import io
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath

import mss
from PIL import Image

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
MAX_WIDTH = 1440


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]


@dataclass(frozen=True)
class Shot:
    png: bytes
    left: int
    top: int
    width: int
    height: int

    def to_pixels(self, x, y) -> tuple[int, int]:
        """Map the model's 0-999 grid to a real pixel on the captured monitor."""
        nx, ny = (min(max(float(v), 0), 999) for v in (x, y))
        return self.left + int(nx / 1000 * self.width), self.top + int(ny / 1000 * self.height)

    def to_grid(self, x: int, y: int) -> tuple[int, int]:
        return (round((x - self.left) / self.width * 1000), round((y - self.top) / self.height * 1000))

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.left + self.width and self.top <= y < self.top + self.height


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str
    process: str


def enable_dpi_awareness() -> None:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def _process_name(hwnd: int) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        return PureWindowsPath(path.value).name.lower() if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def foreground() -> Window:
    hwnd = user32.GetForegroundWindow() or 0
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wintypes.HWND(hwnd), title, 512)
    return Window(hwnd, title.value, _process_name(hwnd) if hwnd else "")


def capture() -> Shot:
    """Capture the monitor that holds the active window."""
    info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    monitor = user32.MonitorFromWindow(user32.GetForegroundWindow(), 1)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise OSError("Could not read the monitor size.")
    r = info.rcMonitor
    area = {"left": r.left, "top": r.top, "width": r.right - r.left, "height": r.bottom - r.top}
    with mss.MSS() as grabber:
        raw = grabber.grab(area)
    image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=4)
    return Shot(out.getvalue(), area["left"], area["top"], area["width"], area["height"])


def move_aside(hwnd: int, x: int, y: int) -> None:
    """Move the floating bar to the other end of the screen if it covers the point."""
    rect = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        return
    if not (rect.left - 8 <= x <= rect.right + 8 and rect.top - 8 <= y <= rect.bottom + 8):
        return
    info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(wintypes.HWND(hwnd), 2), ctypes.byref(info))
    work, height = info.rcWork, rect.bottom - rect.top
    new_top = work.bottom - height - 16 if y < (work.top + work.bottom) // 2 else work.top + 16
    user32.SetWindowPos(wintypes.HWND(hwnd), None, rect.left, new_top, 0, 0, 0x1 | 0x4 | 0x10)
