"""Private apps in real screenshots, and the real stop and pause keys. Run: python -m tests.safety_check"""
import io
import time

from PIL import Image

from tests.record_check import config, form  # sets a separate data folder first
from server import hotkey
from server.win import input as inp, screen, windows

app, hwnd = form()
try:
    windows.bring_to_front(hwnd)
    time.sleep(0.4)
    r = screen.wintypes.RECT()
    windows.user32.GetWindowRect(screen.wintypes.HWND(hwnd), screen.ctypes.byref(r))
    where = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)

    def colours():
        shot = screen.capture()
        image = Image.open(io.BytesIO(shot.png)).convert("RGB")
        fx, fy = image.width / shot.width, image.height / shot.height
        box = [int((r.left + 12 - shot.left) * fx), int((r.top + 12 - shot.top) * fy), int((r.right - 12 - shot.left) * fx), int((r.bottom - 12 - shot.top) * fy)]
        return len(image.crop(box).getcolors(1 << 24))
    seen = colours()
    cfg = config.load()
    cfg["settings"]["private_apps"] = ["Lucky test"]
    config.save(cfg)
    hidden = colours()
    assert seen > 20 and hidden <= 3, (seen, hidden)
    assert not any("Lucky test" in w.title for w in windows.windows())
    print(f"PASS a private window is blacked out ({seen} colours before, {hidden} after) and not listed")
    got = []
    hotkey.listen({"ctrl+alt+x": lambda: got.append("stop"), "ctrl+alt+p": lambda: got.append("pause")})
    inp.press(["ctrl", "alt", "p"])
    inp.press(["ctrl", "alt", "x"])
    time.sleep(0.3)
    assert got == ["pause", "stop"], got
    print("PASS the real keys pause and stop")
finally:
    app.kill()
