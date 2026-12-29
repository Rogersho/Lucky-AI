"""The conversation: message bubbles, live steps, and cards with buttons."""
import re

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

TEXT_WIDTH = 236


def breakable(text: str) -> str:
    """Let very long words, such as links, wrap inside a bubble."""
    return re.sub(r"\S{28}(?=\S)", lambda m: m.group() + "\u200b", text)


class Text(QLabel):
    """A label sized exactly to its wrapped text."""
    def __init__(self, text, name, pad_x=13, pad_y=9):
        super().__init__()
        self.pad = (pad_x, pad_y)
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        self.setText(breakable(text))

    def fit(self) -> None:
        self.ensurePolished()
        box = self.fontMetrics().boundingRect(QRect(0, 0, TEXT_WIDTH, 100000), Qt.TextWordWrap, self.text())
        self.setFixedSize(QSize(box.width() + 2 * self.pad[0] + 4, box.height() + 2 * self.pad[1]))


class Card(QFrame):
    """A message from Lucky AI that waits for a decision."""
    def __init__(self, name, parts, accept, decline, on_accept, on_decline, hint="", on_all=None):
        super().__init__()
        self.setObjectName(name)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 11, 13, 11)
        layout.setSpacing(7)
        layout.setSizeConstraint(QLayout.SetFixedSize)  # never let the chat squash a card
        self.texts = [Text(text, style, *((9, 7) if style == "quote" else (0, 0))) for text, style in parts if text]
        for item in self.texts:
            layout.addWidget(item)
        self.buttons = QWidget()
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 2, 0, 0)
        yes, no = QPushButton(accept), QPushButton(decline)
        yes.setObjectName("primary")
        yes.clicked.connect(on_accept)
        no.clicked.connect(on_decline)
        row.addWidget(yes)
        row.addWidget(no)
        row.addStretch()
        layout.addWidget(self.buttons)
        self.all = None
        if on_all:
            self.all = QPushButton("Approve all in this chat")
            self.all.setObjectName("link")
            self.all.setToolTip("Stop asking until you start a new conversation or close Lucky AI")
            self.all.clicked.connect(on_all)
            layout.addWidget(self.all, 0, Qt.AlignLeft)
        self.hint = Text(hint, "hint", 0, 0) if hint else None
        if self.hint:
            layout.addWidget(self.hint)

    def fit(self) -> None:
        for item in self.texts + ([self.hint] if self.hint else []):
            item.fit()
        self.layout().activate()

    def close_card(self) -> None:
        """Answered: keep the text in the chat, drop the buttons."""
        self.buttons.hide()
        if self.all:
            self.all.hide()
        if self.hint:
            self.hint.hide()


class Chat(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setObjectName("chat")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        body = QWidget()
        body.setObjectName("chatBody")
        self.lines = QVBoxLayout(body)
        self.lines.setContentsMargins(2, 6, 8, 6)
        self.lines.setSpacing(7)
        self.lines.addStretch()
        self.setWidget(body)
        self.steps: Text | None = None
        self.step_lines: list[str] = []
        self.split = False  # a card came in between, so the next step starts a new block
        self.verticalScrollBar().rangeChanged.connect(self.to_end)

    def to_end(self, *_) -> None:
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _put(self, widget, side) -> None:
        self.lines.addWidget(widget, 0, side)
        widget.fit()
        for delay in (0, 60):  # again once the new sizes have settled
            QTimer.singleShot(delay, self.to_end)

    def mine(self, text: str) -> None:
        self.end_steps()
        self._put(Text(text, "mine"), Qt.AlignRight)

    def theirs(self, text: str, problem=False) -> None:
        self.end_steps()
        if text:
            self._put(Text(text, "problem" if problem else "theirs"), Qt.AlignLeft)

    def card(self, card: Card) -> Card:
        self.split = True
        self._put(card, Qt.AlignLeft)
        return card

    # Live steps share one quiet block that grows while Lucky AI works.
    def step(self, text: str) -> None:
        if self.split:
            self.end_steps()
        self.step_lines.append("• " + text)
        self._draw_steps()

    def step_done(self, ok: bool) -> None:
        if self.step_lines:
            self.step_lines[-1] = ("✓" if ok else "✕") + self.step_lines[-1][1:]
            self._draw_steps()

    def approved(self, text: str) -> None:
        """Show what was approved automatically, just above the step it belongs to."""
        self.step_lines.insert(max(len(self.step_lines) - 1, 0), "✓ Approved automatically: " + text)
        self._draw_steps()

    def _draw_steps(self) -> None:
        if not self.steps:
            self.steps = Text("", "steps", 4, 2)
            self._put(self.steps, Qt.AlignLeft)
        self.steps.setText(breakable("\n".join(self.step_lines)))
        self.steps.fit()

    def end_steps(self) -> None:
        self.steps, self.step_lines, self.split = None, [], False

    def clear(self) -> None:
        self.end_steps()
        while self.lines.count() > 1:
            item = self.lines.takeAt(1)
            item.widget().hide()
            item.widget().deleteLater()

    @property
    def empty(self) -> bool:
        return self.lines.count() <= 1


class Composer(QPlainTextEdit):
    """Enter sends, Shift+Enter makes a new line, and the box grows with the text."""
    submitted = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("composer")
        self.setAccessibleName("Message")
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(2)
        self.document().documentLayout().documentSizeChanged.connect(self.grow)
        self.grow()

    def grow(self, *_) -> None:
        # A plain text document measures its height in lines.
        lines = min(max(int(self.document().size().height()), 1), 4)
        self.setFixedHeight(lines * self.fontMetrics().lineSpacing() + 24)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.submitted.emit()
        elif e.key() == Qt.Key_Escape:
            e.ignore()  # the panel handles it
        else:
            super().keyPressEvent(e)

    def insertFromMimeData(self, source):
        self.insertPlainText(source.text()[:8000])
