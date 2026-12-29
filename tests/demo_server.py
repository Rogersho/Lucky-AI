"""A server with invented tasks and a scripted AI, to look at the desktop app without any account or cost.
Run: LUCKY_AI_DATA=<empty folder> LUCKY_AI_PORT=8766 python -m tests.demo_server"""
import json
import os
import threading
import time

import uvicorn

from server import config, history
from server.agent import Agent
from server.app import create_app
from server.providers import Call, Turn
from server.win.screen import enable_dpi_awareness

assert "demo" in str(config.DATA).lower(), "Use a separate demo folder"
config.get_key = lambda _: "demo"


def plan(title, kind, *parts, done=0, app=""):
    return {"title": title, "kind": kind, "app": app, "reply": "I'll make the table and check every price.", "parts": [
        {"title": t, "done_when": w, "done": i < done, "proof": p if i < done else ""} for i, (t, w, p) in enumerate(parts)]}


LAPTOPS = plan("Laptop price table", "large", ("Find 5 laptops under $800", "5 products with prices are found", "5 products, prices checked (12:31)"),
               ("Create the Excel file", "Laptops.xlsx is in Documents", "Laptops.xlsx is in Documents (12:33)"),
               ("Fill in the table", "5 rows with name and price", ""), ("Send it to Eric", "The file shows in Eric's chat", ""), done=2, app="Excel")


def fill():
    for text, outcome, data, answer in (
            ("Make a Christmas poster with Claude", "done", plan("Christmas poster", "large", ("Open Claude", "", "Claude is in front"), ("Start a new chat", "", "the chat was empty"), done=2, app="Claude"), "The poster is ready in the new chat."),
            ("Rename my 48 holiday photos", "done", plan("Rename 48 photos", "small", ("Rename the photos", "", "48 new names"), done=1, app="Files"), "All 48 photos have new names."),
            ("Find laptops under $800 and send the table to Eric", "partial", LAPTOPS, "2 of 4 done. Not finished: Fill in the table; Send it to Eric.")):
        task = history.create(text)
        history.update(task, outcome=outcome, plan=data, answer=answer, seconds=200, cost=0.03)
        history.add_step(task, "[ok] open_app: Open the app")
    if os.environ.get("LUCKY_DEMO_CRASH"):
        history.update(task, outcome="working")  # as if the PC went off in the middle
    history.remember("Eric is my brother, use WhatsApp")
    history.save_task("Monday report", "Put last week's sales in Excel and make a PDF", LAPTOPS)
    history.save_task("Send [file] to [person]", "Send [file] to [person] on WhatsApp", LAPTOPS)
    history.allow("send", "whatsapp.exe", "eric")
    history.note_app("whatsapp", "The search box opens with ctrl+f")


class Slow:
    """Pretends to work: looks around for a while, then says it is done."""
    def __init__(self, *_): self.left, self.screen = 6, False
    def send(self, text, png): return self.reply([], png)

    def reply(self, results, png):
        time.sleep(1.2)
        self.left -= 1
        return Turn(calls=[Call("1", "list_folder", {"path": "C:\\Users", "intent": f"Look at page {self.left}"})], tokens=(900, 40)) \
            if self.left else Turn("The part is ready.", [], (900, 40))

    def close(self): pass


def think(settings, key, system, text, images):
    time.sleep(0.4)
    if "planner" in system[:40]:
        if "newest message:\nWatch" in text:
            return Turn(json.dumps({"kind": "watch", "title": "Watch for 30 minutes", "minutes": 30, "apps": ["Lucky test form"],
                                    "reply": "I'll watch and tell you what needs you."}), [], (1000, 200))
        return Turn(json.dumps({**LAPTOPS, "screen": False, "parts": LAPTOPS["parts"]}), [], (1000, 200))
    if "showed a job" in system[:60]:
        return Turn(json.dumps({"name": "Greet someone", "command": "Greet a person in the test form",
                                "steps": ["In Lucky test form: type [person] in \"Name\"", "In Lucky test form: click \"Greet\" (button)"],
                                "parts": [{"title": "[person] is greeted", "done_when": "The form shows the name"}]}), [], (800, 90))
    return Turn(json.dumps({"passed": True, "proof": "seen", "summary": "The table is ready in Documents."}), [], (1000, 60))


if __name__ == "__main__":
    enable_dpi_awareness()
    cfg = config.load()
    cfg["settings"]["folder"] = str(config.DATA / "Tasks")
    config.save(cfg)
    if not history.load():
        fill()
    app = create_app(lambda emit: Agent(emit, make_session=Slow, think=think), on_shutdown=lambda: setattr(server, "should_exit", True))
    server = uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="error"))
    config.token()
    threading.Timer(600, lambda: setattr(server, "should_exit", True)).start()  # never forgotten in the background
    server.run()
