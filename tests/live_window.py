"""A harmless window for live tests: a text field and a Send button that only records the click."""
import sys

from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QVBoxLayout, QWidget

app = QApplication(sys.argv)
w = QWidget()
w.setWindowTitle("Lucky AI live test")
w.resize(500, 200)
field, send = QLineEdit(), QPushButton("Send")
field.setAccessibleName("Message")
send.clicked.connect(lambda: send.setText("Recorded " + field.text()))
box = QVBoxLayout(w)
box.addWidget(field)
box.addWidget(send)
w.show()
w.activateWindow()
sys.exit(app.exec())
