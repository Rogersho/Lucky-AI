import time

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QVBoxLayout, QWidget)

from . import native
from .chat import Card, Chat, Composer
from .icons import icon
from .pointer import Pointer
from .settings import Settings
from .shapes import ARROW, Bubble, Circle
from .style import STYLE

MARGIN, CIRCLE, PANEL, CHAT_HEIGHT = 26, 68, 384, 380
WELCOME = ("Hi! Tell me what you need. We can talk it over first, and I won't touch anything "
           "until you agree.")
CLICKS = {"click", "double_click", "triple_click", "right_click", "middle_click", "mouse_down"}
LABELS = {"click": "Clicking", "double_click": "Double-clicking", "triple_click": "Selecting",
          "right_click": "Right-clicking", "middle_click": "Clicking", "mouse_down": "Holding the mouse",
          "mouse_up": "Releasing the mouse", "move": "Moving", "drag_and_drop": "Dragging",
          "scroll": "Scrolling", "type": "Typing", "press_key": "Pressing a key", "key_down": "Holding a key",
          "key_up": "Releasing a key", "hotkey": "Using a shortcut", "open_app": "Opening an app",
          "open_url": "Opening a website", "list_controls": "Finding buttons", "switch_to": "Switching",
          "list_open": "Checking what is open", "wait": "Waiting",
          "take_screenshot": "Looking"}


def label(name=""):
    item = QLabel()
    item.setObjectName(name)
    item.setWordWrap(True)
    item.setTextFormat(Qt.PlainText)
    return item


def tool(name, picture, action, size=24):
    b = QPushButton()
    b.setObjectName("send" if size > 30 else "tool")
    b.setIcon(icon(picture))
    b.setIconSize(QSize(size, size))
    b.setToolTip(name)
    b.setAccessibleName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(action)
    return b


class Bar(QWidget):
    """The floating button and the panel that opens beside it."""

    def __init__(self, client):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.client, self.running, self.connected, self.opened = client, False, False, False
        self.view, self.dialog, self.since = "chat", None, None
        self.pending, self.card, self.restored = None, None, False   # the plan or approval being asked
        self.approve_all = False
        self.pointer = Pointer()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Lucky AI")
        self.setStyleSheet(STYLE)

        self.circle = Circle()
        self.circle.setParent(self)
        self.circle.clicked.connect(lambda: self.set_open(not self.opened))
        self.circle.dragged.connect(self.drag_by)
        self.circle.setContextMenuPolicy(Qt.CustomContextMenu)
        self.circle.customContextMenuRequested.connect(self.menu)

        self.name = QLabel("Lucky AI")
        self.name.setObjectName("name")
        self.back = tool("Back to the chat", "back", self.close_history)
        self.fresh = tool("New conversation", "new", self.new)
        self.past = tool("History", "history", self.open_history)
        self.gear = tool("Settings", "settings", self.open_settings)
        head = QHBoxLayout()
        head.setSpacing(2)
        head.addStrut(34)  # same height with and without the buttons
        head.addWidget(self.back)
        head.addWidget(self.name)
        self.all_on = QPushButton("Approve all is on ✕")
        self.all_on.setObjectName("allOn")
        self.all_on.setToolTip("Turn off, so Lucky AI asks you again")
        self.all_on.setCursor(Qt.PointingHandCursor)
        self.all_on.clicked.connect(lambda: self.client.send(type="approve_all", on=False))
        head.addSpacing(8)
        head.addWidget(self.all_on)
        head.addStretch()
        for b in (self.fresh, self.past, self.gear):
            head.addWidget(b)
        self.line = QFrame()
        self.line.setObjectName("line")
        self.line.setFixedHeight(1)

        self.chat = Chat()
        self.chat.setFixedHeight(CHAT_HEIGHT)
        self.status = label("status")
        self.status.setWordWrap(False)
        self.status.setFixedHeight(20)
        self.composer = Composer()
        self.composer.submitted.connect(self.submit)
        self.composer.document().documentLayout().documentSizeChanged.connect(
            lambda *_: QTimer.singleShot(0, self.refresh))
        self.go = tool("Send", "go", self.submit, 40)
        self.halt = tool("Stop (Ctrl+Alt+X)", "stop", self.stop, 40)
        self.foot = QWidget()
        write = QHBoxLayout(self.foot)
        write.setContentsMargins(0, 0, 0, 0)
        write.setSpacing(8)
        write.addWidget(self.composer, 1)
        write.addWidget(self.go, 0, Qt.AlignBottom)
        write.addWidget(self.halt, 0, Qt.AlignBottom)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFixedHeight(CHAT_HEIGHT)
        self.list.itemActivated.connect(self.reuse)
        self.list.itemClicked.connect(self.reuse)
        self.clear = QPushButton("Clear history")
        self.clear.clicked.connect(lambda: client.request("DELETE", "/api/history", self.show_history))

        self.bubble = Bubble()
        self.bubble.setParent(self)
        self.bubble.setFixedWidth(PANEL)
        inside = QVBoxLayout(self.bubble)
        inside.setContentsMargins(ARROW + 14, 12, ARROW + 14, 14)
        inside.setSpacing(6)
        inside.addLayout(head)
        for item in (self.line, self.chat, self.status, self.list, self.clear, self.foot):
            inside.addWidget(item)

        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self.tick)
        client.event.connect(self.on_event)
        client.online.connect(self.on_online)
        self.on_online(False)

    def start(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        saved = QSettings("Lucky AI", "Lucky AI").value("circle") or QSettings("Teta", "Teta").value("circle")
        default = QPoint(area.right() - CIRCLE - 40, area.center().y() - CIRCLE // 2)
        on_screen = isinstance(saved, QPoint) and QGuiApplication.screenAt(saved + QPoint(34, 34))
        self.place(saved if on_screen else default)
        self.show()
        hwnd = int(self.winId())
        if not native.hide_from_screenshots(hwnd):
            self.chat.theirs("I could not hide myself from the AI's view, so I may get in my own way.", True)
        native.register_toggle(hwnd)
        self.client.start(hwnd)

    # Layout: the circle keeps its place on screen, and the panel opens on the side with room.
    def place(self, circle_at: QPoint) -> None:
        screen = QGuiApplication.screenAt(circle_at + QPoint(34, 34)) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = max(area.left(), min(circle_at.x(), area.right() - CIRCLE))
        y = max(area.top(), min(circle_at.y(), area.bottom() - CIRCLE))
        self.bubble.setVisible(self.opened)
        if not self.opened:
            self.setGeometry(x - MARGIN, y - MARGIN, CIRCLE + 2 * MARGIN, CIRCLE + 2 * MARGIN)
            self.circle.move(MARGIN, MARGIN)
            return
        layout = self.bubble.layout()
        layout.activate()
        # Only layouts with wrapped text report a height for a given width.
        self.bubble.setFixedHeight(layout.totalHeightForWidth(PANEL) if layout.hasHeightForWidth()
                                   else layout.totalSizeHint().height())
        height = self.bubble.height()
        right = x + CIRCLE + PANEL + 4 <= area.right()
        panel_x = x + CIRCLE + 4 if right else x - PANEL - 4
        panel_y = max(area.top() + 8, min(y - 26, area.bottom() - height - 8))
        left, top = min(x, panel_x) - MARGIN, min(y, panel_y) - MARGIN
        width = CIRCLE + PANEL + 4 + 2 * MARGIN
        self.setGeometry(left, top, width, max(y + CIRCLE, panel_y + height) - top + MARGIN)
        self.circle.move(x - left, y - top)
        self.bubble.move(panel_x - left, panel_y - top)
        self.bubble.arrow_left = right
        self.bubble.arrow_y = max(36, min(y + CIRCLE // 2 - panel_y, height - 36))
        self.bubble.update()

    def circle_at(self) -> QPoint:
        return self.pos() + self.circle.pos()

    def drag_by(self, delta: QPoint) -> None:
        self.place(self.circle_at() + delta)

    def set_open(self, on: bool) -> None:
        self.opened = on
        self.refresh()
        if on and not self.acting:
            self.activateWindow()
            self.composer.setFocus()

    # Showing state
    @property
    def acting(self) -> bool:
        """Working on the computer or thinking, as opposed to waiting for the user in the chat."""
        return self.running and not (self.pending and self.pending["type"] == "plan")

    def refresh(self) -> None:
        chat = self.view == "chat"
        for widget, visible in (
                (self.back, not chat), (self.all_on, chat and self.approve_all), (self.list, not chat), (self.chat, chat), (self.status, chat),
                (self.foot, chat), (self.fresh, chat and not self.running), (self.past, chat and not self.running),
                (self.gear, chat and not self.running), (self.go, not self.acting), (self.halt, self.acting)):
            widget.setVisible(visible)
        self.clear.setVisible(not chat and bool(self.list.count() and self.list.item(0).data(Qt.UserRole)))
        self.name.setText("Lucky AI" if chat else "History")
        self.composer.setEnabled(self.connected and not self.acting)
        self.go.setEnabled(self.connected)
        self.composer.setPlaceholderText(
            "Connecting to the server…" if not self.connected else "Lucky AI is working…" if self.acting
            else "Reply or change the plan…" if self.pending else "Message Lucky AI…")
        self.place(self.circle_at())

    def say(self, text: str) -> None:
        self.status.setText(text)

    def tick(self) -> None:
        if self.since:
            seconds = int(time.monotonic() - self.since)
            self.say(f"Lucky AI is thinking… {seconds}s" if seconds > 2 else "Lucky AI is thinking…")

    def update_mode(self) -> None:
        """Only while acting: keep the keyboard in the other app, and show the ring around the mouse."""
        native.set_no_activate(int(self.winId()), self.acting)
        self.pointer.set_active(self.acting)
        self.circle.set_busy(self.acting)
        self.refresh()

    def set_running(self, running: bool) -> None:
        self.running = running
        if running:
            self.view = "chat"
            self.clock.start()
        else:
            self.since = None
            self.clock.stop()
            self.say("")
        self.update_mode()

    def on_online(self, online: bool) -> None:
        self.connected = online
        if not online:
            self.close_card()
            self.set_running(False)
        elif not self.restored:
            self.restored = True
            self.client.request("GET", "/api/history", self.restore)
        self.refresh()

    def restore(self, result) -> None:
        """Show the recent conversation again after a restart."""
        ok, data = result
        if self.chat.empty:
            remembered = [h for h in data if not h.get("forgotten")][:6] if ok else []
            for h in reversed(remembered):
                self.chat.mine(h["command"])
                self.chat.theirs(h["answer"] or "This was interrupted. Say \"continue\" to go on.",
                                 h["outcome"] != "done")
            if not remembered:
                self.chat.theirs(WELCOME)

    def on_event(self, e: dict) -> None:
        kind = e["type"]
        if kind == "state":
            self.approve_all = e.get("approve_all", False)
            self.set_running(e["running"])
            if e["pending"] and not self.pending:
                self.ask(e["pending"])
        elif kind == "started":
            self.chat.mine(e["text"])
            self.opened = True
            self.set_running(True)
        elif kind == "approve_all":
            self.approve_all = e["on"]
            self.refresh()
        elif kind == "plan_shown":
            self.chat.theirs(e["text"])
        elif kind == "auto_approved":
            self.chat.approved(e["text"])
        elif kind == "reply":
            self.chat.mine(e["text"])
        elif kind == "thinking":
            self.since = time.monotonic()
            self.tick()
        elif kind == "step":
            self.since = None
            text = f"{LABELS.get(e['action'], 'Working')}: {e['text']}"
            self.chat.step(text)
            self.say("Lucky AI is working…")
        elif kind == "step_done":
            if e["ok"] and e["action"] in CLICKS:
                self.pointer.pulse()
            self.chat.step_done(e["ok"])
        elif kind in ("plan", "approval"):
            self.ask(e)
        elif kind in ("plan_closed", "approval_closed"):
            self.close_card()
            if e.get("agreed"):
                native.focus_window_behind(int(self.winId()))
            self.update_mode()
        elif kind == "finished":
            self.close_card()
            self.chat.theirs(e["text"], e["outcome"] != "done")
            self.opened = True
            self.set_running(False)
        elif kind == "notice":
            self.chat.theirs(e["text"], True)

    def ask(self, e: dict) -> None:
        self.close_card()
        self.pending, self.since = e, None
        if e["type"] == "plan":
            card = Card("plan", [(e["text"], "cardText")], "Do it", "Cancel",
                        lambda: self.client.send(type="agree", id=e["id"]), self.stop,
                        "Or write back to change something.",
                        lambda: self.accept_all(lambda: self.client.send(type="agree", id=e["id"])))
            self.say("")
        else:
            card = Card("approval", [(e["reason"], "approvalTitle"), (f"In: {e['app']}", "hint"),
                                     (e["text"], "quote")], "Approve", "Cancel",
                        lambda: self.answer(e["id"], True), lambda: self.answer(e["id"], False), "",
                        (lambda: self.accept_all(lambda: self.answer(e["id"], True)))
                        if e.get("can_approve_all") else None)
            self.say("Waiting for your approval")
        self.card = self.chat.card(card)
        self.view, self.opened = "chat", True
        self.show()
        self.raise_()
        self.update_mode()
        if e["type"] == "plan":
            self.composer.setFocus()

    def close_card(self) -> None:
        if self.card:
            self.card.close_card()
        self.card, self.pending = None, None

    # Commands
    def submit(self) -> None:
        text = self.composer.toPlainText().strip()
        if not text or self.acting or not self.connected:
            return
        if not self.pending:
            native.focus_window_behind(int(self.winId()))
        if self.client.send(type="run", text=text[:8000]):
            self.composer.clear()

    def stop(self) -> None:
        self.client.send(type="stop")

    def accept_all(self, accept) -> None:
        self.client.send(type="approve_all", on=True)
        accept()

    def answer(self, approval_id: str, ok: bool) -> None:
        self.client.send(type="approve", id=approval_id, ok=ok)

    def new(self) -> None:
        self.client.send(type="new")
        self.chat.clear()
        self.chat.theirs(WELCOME)
        self.view = "chat"
        self.set_open(True)

    def menu(self, at: QPoint) -> None:
        menu = QMenu(self)
        fresh = menu.addAction("New conversation", self.new)
        fresh.setEnabled(not self.running)
        menu.addAction("Quit Lucky AI", self.quit)
        menu.exec(self.circle.mapToGlobal(at))

    def open_settings(self) -> None:
        if self.dialog and self.dialog.isVisible():
            self.dialog.activateWindow()
            return
        self.dialog = Settings(self.client, self)
        self.dialog.show()
        native.hide_from_screenshots(int(self.dialog.winId()))  # an API key may be typed here

    def open_history(self) -> None:
        self.client.request("GET", "/api/history", self.show_history)

    def show_history(self, result) -> None:
        ok, data = result
        if self.running:
            return
        self.list.clear()
        marks = {"done": "✓", "stopped": "■", "error": "✕", "interrupted": "✕"}
        for h in data if ok else []:
            when = h["time"][5:16].replace("T", " ")
            item = QListWidgetItem(f"{marks.get(h['outcome'], '')} {h['command'][:120]}\n{when}")
            item.setData(Qt.UserRole, h["command"])
            item.setToolTip(h["answer"][:500])
            self.list.addItem(item)
        if not self.list.count():
            item = QListWidgetItem("Nothing here yet." if ok else data)
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
        self.view = "history"
        self.refresh()

    def close_history(self) -> None:
        self.view = "chat"
        self.set_open(True)

    def reuse(self, item) -> None:
        """Put an old command back in the box to edit or run. It never runs by itself."""
        text = item.data(Qt.UserRole)
        if text:
            self.close_history()
            self.composer.setPlainText(text)

    def quit(self) -> None:
        QSettings("Lucky AI", "Lucky AI").setValue("circle", self.circle_at())
        self.pointer.set_active(False)
        self.hide()
        self.client.quit()
        QApplication.quit()

    # Window behaviour
    def nativeEvent(self, event_type, message):
        if event_type == b"windows_generic_MSG" and native.is_hotkey(message):
            self.show()
            self.raise_()
            self.set_open(not (self.opened and (self.acting or self.isActiveWindow())))
            return True, 0
        return super().nativeEvent(event_type, message)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_history() if self.view == "history" else self.set_open(False)
        else:
            super().keyPressEvent(e)
