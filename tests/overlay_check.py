"""The border, outline, pressed keys and countdown on the real screen, and what they cost.
Run: python -m tests.overlay_check <LuckyAI.exe> <dotnet folder> <picture folder>. It clicks nothing."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import mss
import mss.tools
from websockets.sync.server import serve

from server.win.screen import enable_dpi_awareness

enable_dpi_awareness()
exe, dotnet, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
data = Path(tempfile.mkdtemp(prefix="lucky-overlay-"))
(data / "token").write_text("x")
sockets, ready = [], threading.Event()


def talk(ws):
    ws.send(json.dumps({"type": "state", "tasks": [], "approve_all": False, "today": {"cost": 0}}))
    sockets.append(ws)
    ready.set()
    try:
        for _ in ws:
            pass
    except Exception:
        pass


def task(state): return {"id": 1, "state": state, "title": "Test", "note": "Filling in the table", "app": "Excel", "screen": True, "parts": [], "pending": None,
                            "now": "Type the price of the first laptop", "seconds": 41, "steps": ["[ok] click: Click the first cell", "[not finished] type: Type the price of the first laptop"]}
def send(**e): sockets[-1].send(json.dumps(e))


def photo(name, area=None):
    with mss.MSS() as m:
        shot = m.grab(area or m.monitors[1])
        mss.tools.to_png(shot.rgb, shot.size, output=str(out / f"{name}.png"))
        return shot


def cpu(pid):
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h, t = k.OpenProcess(0x1000, False, pid), [wintypes.FILETIME() for _ in range(4)]
    k.GetProcessTimes(wintypes.HANDLE(h), *map(ctypes.byref, t))
    k.CloseHandle(wintypes.HANDLE(h))
    return sum((f.dwHighDateTime << 32 | f.dwLowDateTime) / 1e7 for f in t[2:])


server = serve(talk, "127.0.0.1", 8767)
threading.Thread(target=server.serve_forever, daemon=True).start()
app = subprocess.Popen([exe], env={**os.environ, "DOTNET_ROOT": dotnet, "LUCKY_AI_DATA": str(data), "LUCKY_AI_SERVER": "127.0.0.1:8767", "LUCKY_AI_VISIBLE_TEST": "1"})
try:
    assert ready.wait(20)
    time.sleep(1.5)
    before = photo("overlay-none")
    send(type="task", task=1, view=task("working"))
    for left in (3, 2):
        send(type="cue", task=1, cue="countdown", seconds=left, text="Lucky AI is starting to work", stop="Ctrl+Alt+X")
        time.sleep(0.6)
    photo("overlay-countdown")
    send(type="cue", task=1, cue="countdown", seconds=0, text="")
    time.sleep(0.4)
    send(type="cue", task=1, cue="click", rect=[700, 420, 900, 480], label="Click: Save")
    time.sleep(0.4)
    photo("overlay-click")
    send(type="cue", task=1, cue="pulse", x=800, y=450)
    send(type="cue", task=1, cue="keys", keys=["Ctrl", "S"])
    time.sleep(0.15)
    photo("overlay-keys")
    time.sleep(2.5)
    photo("overlay-mouse")  # the ring and the step next to the mouse
    start, begin = cpu(app.pid), time.monotonic()
    time.sleep(8)
    used = (cpu(app.pid) - start) / (time.monotonic() - begin) * 100 / os.cpu_count()
    print(f"{'PASS' if used < 1.5 else 'FAIL'} border only: {used:.2f}% of the processor")
    border = photo("overlay-border")
    middle = border.width // 2
    edge = border.pixel(middle, 2)
    print(f"{'PASS' if edge != before.pixel(middle, 2) else 'FAIL'} border is drawn {edge}")
    send(type="finished", task=1, outcome="done", text="Done.", today={"cost": 0})
    time.sleep(1)
    gone = photo("overlay-after").pixel(middle, 2)
    print(f"{'PASS' if gone != edge else 'FAIL'} border goes away {gone}")
finally:
    app.kill()
    server.shutdown()
