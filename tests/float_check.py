"""Checks the floating C# window by hand-free use: see-through, click-through, focus, screenshots, cost.

Run: python -m tests.float_check <path to LuckyAI.exe> <path to dotnet.exe> [folder for pictures]
It clicks only on its own test window and on the cat, and photographs only that area."""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import mss
from PIL import Image, ImageChops
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = user32.GetForegroundWindow.restype = user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
results = []


def report(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f" ({detail})" if detail else ""), flush=True)


class Backdrop(QWidget):
    """Stands in for the app behind the cat: white, dark and orange, and it counts the clicks it gets."""
    clicks = 0

    def paintEvent(self, _):
        p, w = QPainter(self), self.width()
        for i, colour in enumerate(("#ffffff", "#1e1f24", "#ff8f5a")):
            p.fillRect(QRect(0, i * self.height() // 3, w, self.height() // 3 + 1), QColor(colour))

    def mousePressEvent(self, _):
        self.clicks += 1


app = QApplication([])


def settle(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def window_of(pid, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            owner, title = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            user32.GetWindowTextW(hwnd, title, 64)
            if owner.value == pid and title.value == "Lucky AI desktop" and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True
        user32.EnumWindows(visit, 0)
        if found:
            return found[0]
        settle(0.1)
    raise SystemExit("The app window did not appear.")


def rect_of(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def root_at(x, y):
    return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)


def click(x, y, allowed):
    user32.SetCursorPos(x, y)
    settle(0.12)
    if root_at(x, y) not in allowed:
        return None  # someone else's window: never click there
    user32.mouse_event(2, 0, 0, 0, 0)
    settle(0.05)
    user32.mouse_event(4, 0, 0, 0, 0)
    settle(0.35)
    return True


def cpu_seconds(pid):
    handle, t = kernel32.OpenProcess(0x1000, False, pid), [wintypes.FILETIME() for _ in range(4)]
    kernel32.GetProcessTimes(handle, *t)
    kernel32.CloseHandle(handle)
    return sum((f.dwHighDateTime << 32 | f.dwLowDateTime) / 1e7 for f in t[2:])


def launch(exe, dotnet, visible):
    env = {**os.environ, "DOTNET_ROOT": str(Path(dotnet).parent), "LUCKY_AI_VISIBLE_TEST": "1" if visible else "0",
           "LUCKY_AI_SERVER": "127.0.0.1:9?test"}  # no server, so nothing of the user is opened or changed
    p = subprocess.Popen([exe], env=env)
    return p, window_of(p.pid)


def main():
    exe, dotnet = sys.argv[1:3]
    folder = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    start = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(start))
    process = None
    back = Backdrop()
    back.setWindowTitle("Lucky AI floating check")
    back.setWindowFlag(Qt.FramelessWindowHint)
    try:
        with mss.MSS() as grabber:
            def photo(area):
                shot = grabber.grab(dict(zip(("left", "top", "width", "height"), area)))
                return Image.frombytes("RGB", shot.size, shot.rgb)
            process, hwnd = launch(exe, dotnet, True)
            x, y, w, h = rect_of(hwnd)
            s = user32.GetDpiForWindow(hwnd) / 96
            back.show()
            user32.SetWindowPos(int(back.winId()), 0, x - 20, y - 20, w + 40, h + 40, 0x40)
            settle(1.5)
            clean_colours = {(255, 255, 255), (30, 31, 36), (255, 143, 90)}

            def at(px, py):
                return x + int(px * s), y + int(py * s)
            shot = photo((x - 5, y - 5, w + 10, h + 10))
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                shot.save(folder / "float-closed.png")
            seen = {c for _, c in shot.crop((int(85 * s), 0, w + 10, h + 10)).getcolors(1 << 24)}
            corner = {c for _, c in shot.crop((0, 0, 5, h + 10)).getcolors(1 << 24)}
            cat = len(shot.crop((int(12 * s), int(12 * s), int(60 * s), int(62 * s))).getcolors(1 << 24))
            report("cat is drawn", cat > 100, f"{cat} colours")
            report("1 see-through, no border, no black", seen <= clean_colours and corner <= clean_colours,
                   f"unexpected colours: {len((seen | corner) - clean_colours)}")

            allowed, missed = {int(back.winId()), hwnd}, []
            for px, py in ((2, 2), (66, 36), (65, 8), (3, 69), (300, 36), (495, 69)):
                before = back.clicks
                if click(*at(px, py), allowed) is None or back.clicks != before + 1:
                    missed.append((px, py))
            report("2 clicks beside the cat reach the app behind", not missed, f"missed at {missed}" if missed else "6 of 6")

            back.activateWindow()
            settle(0.2)
            front = user32.GetForegroundWindow()
            before = back.clicks
            cx, cy = at(34, 42)
            user32.SetCursorPos(cx, cy)
            settle(0.15)
            on_cat, end = root_at(cx, cy) == hwnd, wintypes.POINT(cx, cy)
            if on_cat:
                user32.mouse_event(2, 0, 0, 0, 0)
                for _ in range(15):
                    user32.mouse_event(1, -2, 0, 0, 0)  # SetCursorPos alone is not reported as a drag
                    settle(0.015)
                user32.GetCursorPos(ctypes.byref(end))
                user32.mouse_event(4, 0, 0, 0, 0)
                settle(0.3)
            moved = x - rect_of(hwnd)[0]
            report("3a dragging moves the cat", on_cat and moved > 10 and abs(moved - (cx - end.x)) <= 2 and back.clicks == before,
                   f"window {moved} px, mouse {cx - end.x} px")
            report("3b the keyboard stays with the other app",
                   front == int(back.winId()) and user32.GetForegroundWindow() == front)
            back.raise_()
            back.activateWindow()
            settle(0.3)
            x, y, w, h = rect_of(hwnd)
            report("3c stays on top", root_at(*at(34, 42)) == hwnd or click(*at(34, 42), set()) is None
                   and root_at(*at(34, 42)) == hwnd)

            click(*at(34, 42), {hwnd})
            settle(0.3)
            opened = photo((x - 5, y - 5, w + 10, h + 10))
            if folder:
                opened.save(folder / "float-open.png")
            report("3d a click opens the bar, ready to type", user32.GetForegroundWindow() == hwnd
                   and ImageChops.difference(opened, shot).getbbox() is not None)
            click(*at(300, 68), {int(back.winId())})
            report("3e a click elsewhere closes it", root_at(*at(300, 36)) == int(back.winId()))

            user32.SetCursorPos(*at(300, 3))
            levels, times = [], []
            gx, gy = at(1, 34)  # beside the left cheek, where only the glow is
            cpu, begin = cpu_seconds(process.pid), time.monotonic()
            while time.monotonic() - begin < 14:  # always holds a whole breath, also after a rest
                levels.append(sum(sum(p) for p in photo((gx, gy, 10, 24)).get_flattened_data()) / 240)
                times.append(time.monotonic())
                settle(0.02)
            cpu = (cpu_seconds(process.pid) - cpu) / (times[-1] - begin) * 100 / os.cpu_count()
            if folder:
                photo((x - 5, y - 5, w + 10, h + 10)).save(folder / "float-glow.png")
            jumps = max(abs(a - b) for a, b in zip(levels, levels[1:]))
            span = max(levels) - min(levels)
            report("5a the glow fades smoothly", span > 3 and jumps < span * 0.35, f"range {span:.1f}, biggest step {jumps:.1f}")
            report("5b light on the PC", cpu < 0.6, f"{cpu:.2f}% of the processor")
            process.kill()
            process.wait()

            process, hwnd = launch(exe, dotnet, False)
            x, y, w, h = rect_of(hwnd)
            settle(1.5)
            seen = {c for _, c in photo((x, y, w, h)).getcolors(1 << 24)}
            settle(0.2)
            report("4 hidden from screenshots", seen <= clean_colours and user32.IsWindowVisible(hwnd))
    finally:
        user32.mouse_event(4, 0, 0, 0, 0)
        user32.SetCursorPos(start.x, start.y)
        if process:
            process.kill()
    sys.exit(0 if results and all(results) else 1)


if __name__ == "__main__":
    main()
