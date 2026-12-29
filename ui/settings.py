import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)

from .style import STYLE


class Settings(QDialog):
    def __init__(self, client, parent=None):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.client, self.providers, self.current = client, {}, ""
        self.setWindowTitle("Lucky AI settings")
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(460)

        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(self._show)
        add = QPushButton("Add")
        add.clicked.connect(self._add)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.choice, 1)
        row.addWidget(add)

        self.model, self.url, self.key = QLineEdit(), QLineEdit(), QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.url_label = QLabel("Address")
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.addRow("AI provider", row)
        form.addRow("Model", self.model)
        form.addRow(self.url_label, self.url)
        form.addRow("API key", self.key)

        hint = QLabel("Your key is stored in Windows Credential Manager. While Lucky AI works, screenshots of your "
                      "screen are sent to the provider you choose.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.save = QPushButton("Save and test")
        self.save.setObjectName("primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self._save)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(close)
        buttons.addWidget(self.save)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(self.message)
        layout.addLayout(buttons)
        client.request("GET", "/api/config", self._loaded)

    def _loaded(self, result) -> None:
        ok, data = result
        self.save.setEnabled(ok)
        if not ok:
            self.message.setText(data)
            return
        self.providers = data["providers"]
        self.choice.blockSignals(True)
        self.choice.clear()
        for provider_id, p in self.providers.items():
            self.choice.addItem(p["label"], provider_id)
        self.choice.setCurrentIndex(self.choice.findData(data["active"]))
        self.choice.blockSignals(False)
        self._show()

    def _show(self) -> None:
        self.current = self.choice.currentData()
        p = self.providers[self.current]
        self.model.setText(p["model"])
        self.model.setPlaceholderText("Model name from your provider")
        self.url.setText(p.get("base_url", ""))
        self.url.setVisible(p["kind"] == "openai")
        self.url_label.setVisible(p["kind"] == "openai")
        self.key.clear()
        self.key.setPlaceholderText("Saved. Leave empty to keep it" if p.get("has_key")
                                    else "Paste your key" if p.get("needs_key", True) else "Not needed")
        self.message.clear()

    def _add(self) -> None:
        name, ok = QInputDialog.getText(self, "Add AI provider", "Name (any OpenAI-compatible service):")
        provider_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
        if not ok or not provider_id:
            return
        if provider_id not in self.providers:
            self.providers[provider_id] = {"label": name.strip()[:60], "kind": "openai", "model": "",
                                           "base_url": "https://", "needs_key": True}
            self.choice.addItem(name.strip()[:60], provider_id)
        self.choice.setCurrentIndex(self.choice.findData(provider_id))

    def _save(self) -> None:
        provider_id, p = self.current, self.providers[self.current]
        p["model"], key = self.model.text().strip(), self.key.text().strip()
        body = {k: p[k] for k in ("label", "kind", "model", "needs_key")}
        if p["kind"] == "openai":
            p["base_url"] = body["base_url"] = self.url.text().strip()
        base = f"/api/providers/{provider_id}"
        steps = [("PUT", base, body)]
        if key:
            steps.append(("PUT", base + "/key", {"key": key}))
        steps += [("PUT", "/api/active", {"provider": provider_id}), ("POST", base + "/test", None)]
        self.save.setEnabled(False)
        self.choice.setEnabled(False)
        self.message.setText("Testing the connection…")

        def advance(result=(True, None)):
            ok, data = result
            if ok and steps:
                method, path, payload = steps.pop(0)
                self.client.request(method, path, advance, payload)
                return
            self.save.setEnabled(True)
            self.choice.setEnabled(True)
            if ok and key:
                p["has_key"] = True
                self._show()
            self.message.setText(data["message"] if ok else data)
        advance()
