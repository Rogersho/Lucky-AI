"""Drives real windows through the real agent with scripted steps instead of an AI. Moves your mouse.
Run: python -m tests.live_check"""
import subprocess
import sys
import threading
import time

import uiautomation as auto

from server import config
from server.agent import Agent
from server.providers import Call, Turn
from server.win import screen

screen.enable_dpi_awareness()
config.get_key = lambda _: "unused"


class Script:
    """Each step is (action, args) or a function of the last list_controls result."""
    def __init__(self, steps): self.steps, self.last, self.log = list(steps), [], []
    def send(self, text, png): return self.next()
    def reply(self, results, png):
        self.log += [(r.call.name, r.data.get("error")) for r in results]
        for r in results:
            self.last = r.data.get("controls", self.last)
        return self.next()
    def next(self):
        if not self.steps:
            return Turn("done")
        step = self.steps.pop(0)
        name, args = step(self.last) if callable(step) else step
        return Turn(calls=[Call(str(len(self.steps)), name, args)])
    def close(self): pass


def at(label, action="click"):
    def find(controls):
        c = next(c for c in controls if c["name"].startswith(label))
        return action, {"x": c["x"], "y": c["y"], "intent": f"Use {label}"}
    return find


def run(steps, approve=True, stop_after=None):
    done, asked, end = threading.Event(), [], {}
    script = Script(steps)

    def emit(e):
        if e["type"] == "approval":
            asked.append(e["reason"])
            threading.Timer(0.3, agent.approve, (e["id"], approve)).start()
        if e["type"] == "finished":
            end.update(e)
            done.set()
    agent = Agent(emit, make_session=lambda *_: script, talk_first=False)
    agent.start("test")
    if stop_after:
        time.sleep(stop_after)
        agent.stop()
    assert done.wait(40), "run did not finish"
    return end, asked, script.log


def label_of(prefix):
    w = auto.WindowControl(searchDepth=1, Name="Lucky AI live test")
    return next((c.Name for c in w.GetChildren() if c.Name.startswith(prefix)), None)


print("Calculator:", *run([("open_app", {"name": "Calculator"}), ("list_controls", {}), at("Five"),
                           at("Multiply"), at("Eight"), at("Equals")]))
result = auto.WindowControl(searchDepth=1, Name="Calculator").TextControl(AutomationId="CalculatorResults").Name
print("  shows:", result)
auto.WindowControl(searchDepth=1, Name="Calculator").GetWindowPattern().Close()

window = subprocess.Popen([sys.executable, "-m", "tests.live_window"])
try:
    time.sleep(2.5)
    fill = [("list_controls", {}), at("Message"), ("type", {"text": "Muraho é ☕ test"}), at("Send")]
    print("Denied:", *run(fill, approve=False), "| button:", label_of("Send") or label_of("Recorded"))
    print("Approved:", *run([("hotkey", {"keys": ["ctrl", "a"]}), *fill]), "| button:", label_of("Recorded"))
    print("Stopped:", *run([("hotkey", {"keys": ["ctrl", "a"]}),
                            ("list_controls", {}), at("Message"), ("type", {"text": "x" * 3000})], stop_after=5))
finally:
    window.terminate()
