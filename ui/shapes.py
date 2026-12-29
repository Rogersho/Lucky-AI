"""The two shapes in the design: the round button and the speech-bubble panel."""
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QApplication, QFrame, QGraphicsDropShadowEffect

from . import icons
from .style import ORANGE

ARROW = 14


def shadow(widget, blur=26, y=6):
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, y)
    effect.setColor(QColor(20, 30, 90, 85))
    widget.setGraphicsEffect(effect)


class Circle(QAbstractButton):
    """Click to open or collapse, drag to move. An orange arc turns while Lucky AI works."""
    dragged = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.setFixedSize(68, 68)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Lucky AI")
        self.setToolTip("Lucky AI (Ctrl+Alt+Space). Right-click for more.")
        shadow(self)
        self.press_at, self.moved = None, False
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.update)

    def set_busy(self, on: bool) -> None:
        self.timer.start() if on else self.timer.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fill = QLinearGradient(0, 0, 0, self.height())
        fill.setColorAt(0, QColor("#14235F" if self.underMouse() else "#0F1D55"))
        fill.setColorAt(1, QColor("#050F3A"))
        p.setPen(QPen(QColor("#A9BCFF"), 2) if self.hasFocus() else Qt.NoPen)
        p.setBrush(fill)
        p.drawEllipse(QRectF(self.rect()).adjusted(2, 2, -2, -2))
        icons.paint(p, "pencil", QRectF(17, 16, 35, 35))
        if self.timer.isActive():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(ORANGE), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(self.rect()).adjusted(4, 4, -4, -4), int(-time.monotonic() * 270 % 360) * 16, 90 * 16)

    def mousePressEvent(self, e):
        self.press_at, self.moved = e.globalPosition().toPoint(), False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.press_at is None or not e.buttons() & Qt.LeftButton:
            return
        now = e.globalPosition().toPoint()
        if self.moved or (now - self.press_at).manhattanLength() > QApplication.startDragDistance():
            self.moved = True
            self.dragged.emit(now - self.press_at)
            self.press_at = now

    def mouseReleaseEvent(self, e):
        if self.moved:
            self.setDown(False)  # a drag is not a click
        else:
            super().mouseReleaseEvent(e)
        self.press_at = None


class Bubble(QFrame):
    """White rounded panel with an arrow pointing at the circle."""
    def __init__(self):
        super().__init__()
        self.arrow_left, self.arrow_y = True, 60
        shadow(self, 34, 8)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        body = QRectF(self.rect()).adjusted(ARROW, 0, -ARROW, 0)
        path = QPainterPath()
        path.addRoundedRect(body, 20, 20)
        edge, tip = (body.left() + 1, 1.0) if self.arrow_left else (body.right() - 1, self.width() - 1.0)
        arrow = QPainterPath(QPointF(edge, self.arrow_y - 15))
        arrow.lineTo(tip, self.arrow_y)
        arrow.lineTo(edge, self.arrow_y + 15)
        arrow.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(path.united(arrow))
