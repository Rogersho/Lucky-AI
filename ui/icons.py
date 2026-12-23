from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .style import BLUE, GREY, ORANGE, RED

_TOOTH = "".join(f'<rect x="21" y="5" width="10" height="10" rx="2.5" transform="rotate({a} 26 26)"/>'
                 for a in range(0, 360, 45))
_LINE = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'
SHAPES = {
    "go": f'<circle cx="26" cy="26" r="25" fill="{BLUE}"/>'
          f'<path d="M15 26H37M28 17l9 9-9 9" {_LINE} stroke="white" stroke-width="4"/>',
    "stop": f'<circle cx="26" cy="26" r="25" fill="{RED}"/><rect x="18" y="18" width="16" height="16" rx="3" fill="white"/>',
    "settings": f'<g fill="{GREY}">{_TOOTH}<circle cx="26" cy="26" r="15"/></g><circle cx="26" cy="26" r="6.5" fill="white"/>',
    "history": f'<g {_LINE} stroke="{GREY}" stroke-width="4"><path d="M9.5 27A17.5 17.5 0 1 1 15 39"/>'
               f'<path d="M27 17v10l7 4"/></g><path d="M3 25h13l-6.5 8z" fill="{GREY}"/>',
    "new": f'<path d="M26 11v30M11 26h30" {_LINE} stroke="{GREY}" stroke-width="4.5"/>',
    "back": f'<path d="M37 26H15M24 17l-9 9 9 9" {_LINE} stroke="{GREY}" stroke-width="4"/>',
    "pencil": '<g transform="rotate(45 24 25)" fill="white"><path d="M19 3h10a3 3 0 0 1 3 3v4H16V6a3 3 0 0 1 3-3z"/>'
              '<path d="M16 13h16v25l-6.4 9.5a2 2 0 0 1-3.2 0L16 38z"/></g>'
              f'<rect x="27" y="40" width="20" height="4.6" rx="2.3" fill="{ORANGE}"/>',
}


def paint(painter: QPainter, name: str, rect: QRectF) -> None:
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 52 52">{SHAPES[name]}</svg>'
    QSvgRenderer(QByteArray(svg.encode())).render(painter, rect)


def icon(name: str) -> QIcon:
    image = QPixmap(104, 104)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    paint(painter, name, QRectF(0, 0, 104, 104))
    painter.end()
    return QIcon(image)
