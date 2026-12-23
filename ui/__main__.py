import sys

from PySide6.QtWidgets import QApplication

from .bar import Bar
from .client import Client


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    bar = Bar(Client())
    bar.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
