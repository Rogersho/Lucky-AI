"""Screenshots and window lookups. All coordinates are physical pixels."""
import ctypes
import io
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import PureWindowsPath

import mss
from PIL import Image, ImageDraw

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.ReleaseDC.restype = ctypes.c_int
user32.PrintWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.restype = wintypes.BOOL
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
MAX_WIDTH = 1440


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class _BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD)]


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
        try:
            raw = grabber.grab(area)
        except Exception as error:
            raise OSError("Could not capture the screen. Windows may be locked or showing a permission prompt.") from error
    image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    _hide_private(image, area["left"], area["top"])
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=4)
    return Shot(out.getvalue(), area["left"], area["top"], area["width"], area["height"])


def sketch() -> bytes:
    """A tiny grey picture of the screen, only to notice whether something still moves. It never leaves this program."""
    with mss.MSS() as grabber:
        try:
            raw = grabber.grab(grabber.monitors[0])
        except Exception as error:
            raise OSError("Could not look at the screen.") from error
    return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX").convert("L").resize((160, 90), Image.BOX).tobytes()


def same(one: bytes, two: bytes) -> bool:
    """A blinking cursor or a clock does not count as a change."""
    return len(one) == len(two) and sum(abs(a - b) > 6 for a, b in zip(one, two)) < len(one) * 0.004


def _hide_private(image: Image.Image, left: int, top: int) -> None:
    """Paint private windows black where they are really visible, back to front."""
    from .. import private
    from .windows import all_windows
    if not private._names():
        return
    items = [w for w in all_windows() if not user32.IsIconic(wintypes.HWND(w.hwnd))]
    if not any(private.is_private(w.title, w.process) for w in items):
        return
    mask = Image.new("1", image.size, 0)
    draw = ImageDraw.Draw(mask)
    for window in reversed(items):
        rect = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(window.hwnd), ctypes.byref(rect))
        draw.rectangle((rect.left - left, rect.top - top, rect.right - left, rect.bottom - top),
                       fill=1 if private.is_private(window.title, window.process) else 0)
    image.paste((0, 0, 0), (0, 0), mask)


def window_png(hwnd: int) -> bytes | None:
    """A picture of one window, even when another window covers it. None if Windows cannot draw it."""
    rect = wintypes.RECT()
    if user32.IsIconic(wintypes.HWND(hwnd)) or not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        return None
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 50 or height < 50:
        return None
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        return None
    memory = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height) if memory else None
    if not memory or not bitmap:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory:
            gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen_dc)
        return None
    try:
        gdi32.SelectObject(memory, bitmap)
        if not user32.PrintWindow(wintypes.HWND(hwnd), memory, 2):
            return None
        header = (ctypes.c_byte * 40)()
        ctypes.memmove(header, bytes(_BitmapHeader(40, width, -height, 1, 32)), ctypes.sizeof(_BitmapHeader))
        pixels = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen_dc)
    image = Image.frombytes("RGB", (width, height), pixels.raw, "raw", "BGRX")
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=4)
    return out.getvalue()


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds() -> float:
    """How long nobody has touched the mouse or keyboard."""
    info = _LastInput(cbSize=ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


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
