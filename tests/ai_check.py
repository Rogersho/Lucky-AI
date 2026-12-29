"""Runs one real task with the AI provider saved in Settings. Costs a few requests and moves your mouse.
Approvals are always refused. Run: python -m tests.ai_check "your task" [model] """
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

from server import config, history
from server.agent import Agent
from server.win import screen, windows

screen.enable_dpi_awareness()
replies = [r for r in [os.environ.get("LUCKY_AI_TEST_REPLY")] if r]
start, done = time.monotonic(), threading.Event()


def emit(e):
    if e["type"] != "thinking":
        print(f"{time.monotonic() - start:5.1f}s", {k: v for k, v in e.items() if k != "id"}, flush=True)
    if e["type"] == "approval":
        threading.Timer(0.2, agent.approve, (e["id"], False)).start()
    if e["type"] == "plan":  # LUCKY_AI_TEST_REPLY is said to the first plan, later plans are accepted
        threading.Timer(0.3, agent.say, (replies.pop(0) if replies else "yes",)).start()
    if e["type"] == "finished":
        done.set()


if len(sys.argv) > 2:  # try another model without changing the saved settings
    settings = config.load()
    settings["providers"][settings["active"]]["model"] = sys.argv[2]
    config.load = lambda: settings
agent = Agent(emit)
find = ctypes.WinDLL("user32").FindWindowW
find.restype = wintypes.HWND
agent.overlay_hwnd = find(None, "Lucky AI") or 0
only = os.environ.get("LUCKY_AI_TEST_WINDOW")
if only:  # refuse to act on anything except the test window
    real = agent.make_desktop

    class Guarded(real):
        def context(self, *args):
            if screen.foreground().title not in only.split("|"):
                raise OSError(f"Test stopped: {screen.foreground().title!r} is in front, not {only!r}.")
            return super().context(*args)
    agent.make_desktop = Guarded
    everything = windows.everything  # do not send the names of the user's real windows
    windows.everything = lambda: [i for i in everything() if i.title in only.split("|")]
notes = os.environ.get("LUCKY_AI_TEST_NOTES")
if only or notes:  # and not the user's real history either
    history.notes = lambda: notes or ""
agent.start(sys.argv[1] if len(sys.argv) > 1 else "Open Calculator and work out 45 x 12. Tell me the answer.")
if not done.wait(80):
    agent.stop()
    print("Timed out")
agent.shutdown()
