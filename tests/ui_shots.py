"""Photographs the desktop app with invented tasks.
Run: python -m tests.ui_shots <LuckyAI.exe> <dotnet folder> <picture folder> <bar|pages|lesson|crash> [dark]"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import httpx
from websockets.sync.client import connect
import json

from server.win import input as inp, screen, uia

screen.enable_dpi_awareness()
u = ctypes.windll.user32
u.FindWindowW.restype = u.WindowFromPoint.restype = u.GetAncestor.restype = wintypes.HWND
exe, dotnet, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
data = out / f"demo-data-{sys.argv[4]}"
shutil.rmtree(data, ignore_errors=True)
data.mkdir(parents=True)
env = {**os.environ, "LUCKY_AI_DATA": str(data), "LUCKY_AI_PORT": "8766", "LUCKY_AI_SERVER": "127.0.0.1:8766", "DOTNET_ROOT": dotnet,
       "LUCKY_AI_VISIBLE_TEST": "1", "LUCKY_AI_PAGE": "Tasks"}
what, dark = sys.argv[4], "dark" in sys.argv[5:]
if what == "crash":
    env["LUCKY_DEMO_CRASH"] = "1"
if dark:
    env["LUCKY_AI_DARK"] = "1"


def save(title, name):
    hwnd = u.FindWindowW(None, title)
    r = wintypes.RECT()
    u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    import mss, mss.tools
    with mss.MSS() as m:
        shot = m.grab({"left": max(r.left, 0), "top": max(r.top, 0), "width": r.right - r.left, "height": r.bottom - r.top})
        mss.tools.to_png(shot.rgb, shot.size, output=str(out / f"{name}{'-dark' if dark else ''}.png"))
    print(name, r.right - r.left, r.bottom - r.top)

def press(name, window="Lucky AI"):
    """A real click on a button, found by its name."""
    hwnd = u.FindWindowW(None, window)
    found = None
    for _ in range(30):
        found = uia.find(hwnd, name)
        if found:
            break
        time.sleep(0.2)
    assert found, f"no button {name}"
    x, y = (found.rect[0] + found.rect[2]) // 2, (found.rect[1] + found.rect[3]) // 2
    inp.move(x, y, 0.1)
    time.sleep(0.2)  # the cat only takes clicks when the mouse is on it
    under = u.GetAncestor(wintypes.HWND(u.WindowFromPoint(wintypes.POINT(x, y))), 2)
    assert under == hwnd, f"{name}: another window is in front, so nothing was clicked"
    inp.click()
    time.sleep(1.2)


def send(ws, **message): ws.send(json.dumps(message))


def until(ws, kind):
    while True:
        e = json.loads(ws.recv(timeout=15))
        if e["type"] == kind:
            return e


def bar(ws):
    save("Lucky AI", "tasks")
    send(ws, type="run", text="Find 5 laptops under $800 and send the table to Eric")
    pending = until(ws, "plan")
    time.sleep(1.5)
    save("Lucky AI desktop", "plan")
    send(ws, type="agree", id=pending["id"])
    time.sleep(3)
    save("Lucky AI desktop", "working")
    save("Lucky AI", "tasks-working")
    send(ws, type="pause", on=True)
    time.sleep(1)
    save("Lucky AI desktop", "paused")
    send(ws, type="stop")
    time.sleep(1.5)
    save("Lucky AI desktop", "stopped")
    send(ws, type="run", text="Watch my computer for 30 minutes")
    pending = until(ws, "plan")
    time.sleep(1.5)
    save("Lucky AI desktop", "watch-plan")
    send(ws, type="agree", id=pending["id"])
    time.sleep(2.5)
    save("Lucky AI desktop", "watching")
    send(ws, type="stop")
    time.sleep(1.5)
    save("Lucky AI desktop", "watch-report")


def pages(ws):
    for name in ("Saved tasks", "Memory", "Permissions", "Reports", "Settings"):
        press(name)
        save("Lucky AI", name.lower().replace(" ", "-"))
    r = wintypes.RECT()
    u.GetWindowRect(wintypes.HWND(u.FindWindowW(None, "Lucky AI")), ctypes.byref(r))
    inp.move((r.left + r.right) // 2, (r.top + r.bottom) // 2, 0.1)
    inp.scroll("down", 900)
    time.sleep(0.8)
    save("Lucky AI", "settings-2")


def crash(ws):
    save("Lucky AI desktop", "offer")
    press("Not now", "Lucky AI desktop")
    head = {"Authorization": f"Bearer {token}"}
    print("offered once only:", all(t["outcome"] != "interrupted" for t in httpx.get("http://127.0.0.1:8766/api/unfinished", headers=head).json()))


def lesson(ws):
    from tests.record_check import form, write
    press("Saved tasks")
    press("Teach by showing")
    save("Lucky AI", "teach")
    press("Record")
    app_, hwnd = form()
    try:
        edit = next(c for c, _ in uia.auto.WalkControl(uia.auto.ControlFromHandle(hwnd)) if c.ControlTypeName == "EditControl").BoundingRectangle
        inp.move((edit.left + edit.right) // 2, (edit.top + edit.bottom) // 2, 0.1)
        inp.click()
        time.sleep(0.4)
        write("Eric")
        press("Greet", "Lucky test form")
        save("Lucky AI desktop", "recording")
    finally:
        app_.kill()
    press("Stop", "Lucky AI desktop")
    time.sleep(2.5)
    save("Lucky AI", "review")
    press("Save")
    time.sleep(1)
    save("Lucky AI", "lesson-saved")
    from server import config
    config.DATA, config.FILE = data, data / "config.json"
    from server import history
    print([(s["name"], s["command"], s["plan"].get("shown")) for s in history.rows("saved")][-1])


server = subprocess.Popen([sys.executable, "-m", "tests.demo_server"], env=env)
app = None
try:
    for _ in range(80):
        try:
            token = (data / "token").read_text()
            httpx.get("http://127.0.0.1:8766/api/config", headers={"Authorization": f"Bearer {token}"}).raise_for_status()
            break
        except (OSError, httpx.HTTPError):
            time.sleep(0.25)
    app = subprocess.Popen([exe], env=env)
    time.sleep(6)
    with uia.thread_context(), connect("ws://127.0.0.1:8766/ws", additional_headers={"Authorization": f"Bearer {token}"}, origin=None) as ws:
        {"bar": bar, "pages": pages, "lesson": lesson, "crash": crash}[what](ws)
finally:
    if app: app.kill()
    server.kill()
