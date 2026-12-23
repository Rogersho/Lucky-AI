"""A fake chat app for live tests. An old chat is open, and nothing is ever sent anywhere."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

app = QApplication(sys.argv)
w = QWidget(None, Qt.WindowStaysOnTopHint)  # keeps the test away from real apps behind it
w.setWindowTitle("Helper")
w.setStyleSheet("*{font-size:17px}")
new, title, old, field = QPushButton("+ New"), QLabel("Kitchen paint ideas"), QListWidget(), QLineEdit()
chats = QListWidget()
chats.addItems(["Kitchen paint ideas", "Trip budget"])
old.addItems(["You: Which paint suits a small kitchen?", "Helper: A light, washable one works well."])
field.setPlaceholderText("Reply...")
field.setAccessibleName("Prompt")


def log(text):
    print(text, flush=True)


def start():
    log("NEW")
    title.setText("New chat")
    old.clear()
    field.clear()
    field.setFocus()


def sent():
    log(f"SENT in [{title.text()}]: {field.text()}")
    old.addItem("You: " + field.text())
    field.clear()


new.clicked.connect(start)
field.returnPressed.connect(sent)
field.textEdited.connect(lambda t: log(f"TYPING in [{title.text()}]") if len(t) == 1 else None)
side, main, row = QVBoxLayout(), QVBoxLayout(), QHBoxLayout(w)
side.addWidget(new)
side.addWidget(chats)
for item in (title, old, field):
    main.addWidget(item)
row.addLayout(side, 1)
row.addLayout(main, 4)
w.showMaximized()
w.activateWindow()
sys.exit(app.exec())
