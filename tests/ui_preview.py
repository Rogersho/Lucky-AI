"""Saves pictures of the UI states without a server. Run: python -m tests.ui_preview <folder>"""
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from ui.bar import Bar
from ui.client import Client
from ui.settings import Settings

app = QApplication(sys.argv)
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
client = Client()
bar = Bar(client)
bar.place(QPoint(300, 200))
bar.on_online(True)


def save(widget, name):
    widget.show()
    for _ in range(5):  # let sizes and scrolling settle
        app.processEvents()
        time.sleep(0.02)
    widget.grab().save(str(out / f"{name}.png"))


save(bar, "collapsed")
bar.restore((True, []))
bar.set_open(True)
save(bar, "opened")
bar.on_event({"type": "started", "text": "Tell Eric I'm late"})
bar.on_event({"type": "plan", "id": "1", "text": "I'll use your open WhatsApp tab, find the chat with Eric and "
                                                "write: \"Hi Eric, I'm running late.\""})
save(bar, "plan")
bar.on_event({"type": "plan_closed", "agreed": False})
bar.on_event({"type": "reply", "text": "say 10 minutes late"})
bar.on_event({"type": "plan", "id": "2", "text": "OK. I'll write: \"Hi Eric, I'm running 10 minutes late.\""})
bar.close_card()
bar.update_mode()
for action, text in (("switch_to", "Go to the WhatsApp tab"), ("click", "Open the chat with Eric")):
    bar.on_event({"type": "step", "action": action, "text": text})
    bar.on_event({"type": "step_done", "ok": True, "action": action})
bar.on_event({"type": "step", "action": "type", "text": "Write the message"})
save(bar, "running")
bar.on_event({"type": "approval", "id": "3", "reason": 'Press "Send"', "app": "WhatsApp - Google Chrome",
              "text": "Hi Eric, I'm running 10 minutes late.", "can_approve_all": True})
save(bar, "approval")
bar.on_event({"type": "approve_all", "on": True})
bar.on_event({"type": "approval_closed"})
bar.on_event({"type": "step_done", "ok": True, "action": "type"})
bar.on_event({"type": "step", "action": "press_key", "text": "Send the message"})
bar.on_event({"type": "auto_approved", "text": "Press Enter, which may send the message"})
bar.on_event({"type": "step_done", "ok": True, "action": "press_key"})
save(bar, "approve_all")
bar.on_event({"type": "approval_closed"})
bar.on_event({"type": "step_done", "ok": True, "action": "type"})
bar.on_event({"type": "finished", "outcome": "done", "text": "Done. The message to Eric was sent."})
bar.composer.setPlainText("Thanks! Now open my budget in Excel and add the taxi from this morning")
app.processEvents()
save(bar, "finished")
bar.show_history((True, [{"time": "2026-12-23T12:15:00", "command": "Open Calculator and work out 45 x 12",
                          "outcome": "done", "answer": "540"}]))
save(bar, "history")
s = Settings(client)
s._loaded((True, {"active": "gemini", "providers": {
    "gemini": {"label": "Google Gemini", "kind": "gemini", "model": "gemini-helium", "has_key": True}}}))
s.message.setText("Connected.")
save(s, "settings")
