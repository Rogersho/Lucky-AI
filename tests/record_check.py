"""Teaching by showing on a small window of our own. Moves the mouse for a few seconds. Run: python -m tests.record_check"""
import subprocess
import tempfile
import time
from pathlib import Path

from server import config

folder = Path(tempfile.mkdtemp(prefix="lucky-record-"))
config.DATA, config.FILE = folder, folder / "config.json"
from server.record import Recorder  # noqa: E402
from server.win import input as inp, screen, uia, windows  # noqa: E402

screen.enable_dpi_awareness()


def form(title="Lucky test form"):
    app = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).parent / "form.ps1"), title],
                           creationflags=0x08000000)
    for _ in range(100):
        window = next((w for w in windows.all_windows() if w.title == title), None)
        if window:
            time.sleep(0.5)
            return app, window.hwnd
        time.sleep(0.1)
    app.kill()
    raise SystemExit("The test window did not open")


def go(hwnd, name):
    r = uia.find(hwnd, name).rect
    inp.move((r[0] + r[2]) // 2, (r[1] + r[3]) // 2, 0.1)
    inp.click()
    time.sleep(0.5)


def write(text):
    for c in text:
        inp.type_char(c)
        time.sleep(0.03)
    time.sleep(0.4)


if __name__ == "__main__":
    app, hwnd = form()
    recorder = Recorder()
    try:
        with uia.thread_context():
            windows.bring_to_front(hwnd)
            recorder.start()
            for name, text in (("Name", "Eric"), ("Password", "hunter2")):
                rect = next(c for c, _ in uia.auto.WalkControl(uia.auto.ControlFromHandle(hwnd)) if c.ControlTypeName == "EditControl" and c.Name == name).BoundingRectangle
                inp.move((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2, 0.1)
                inp.click()
                time.sleep(0.5)
                write(text)
            go(hwnd, "Greet")
            inp.press(["ctrl", "s"])
            time.sleep(0.4)
            steps = recorder.stop()
            print("\n".join(steps))
            assert any('type "Eric" in "Name"' in s for s in steps)
            assert any("password" in s and "not recorded" in s for s in steps) and "hunter2" not in str(steps)
            assert any('click "Greet" (button)' in s for s in steps) and steps[-1].endswith("press ctrl+s")
            cfg = config.load()
            cfg["settings"]["private_apps"] = ["lucky test"]
            config.save(cfg)
            private = Recorder()
            private.start()
            go(hwnd, "Greet")
            inp.press(["ctrl", "s"])
            time.sleep(0.4)
            assert private.stop() == [], private.steps
            print("ALL RECORDING CHECKS PASSED")
    finally:
        recorder.stop()
        app.kill()
