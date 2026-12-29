"""Connection to the Lucky AI server. This file is the UI's only link to it."""
import json
import os
import threading
from pathlib import Path

import httpx
from PySide6.QtCore import QObject, Signal
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

ADDRESS = os.environ.get("LUCKY_AI_SERVER", "127.0.0.1:8765")
TOKEN_FILE = Path(__file__).resolve().parent.parent / "data" / "token"


def _headers() -> dict:
    return {"Authorization": f"Bearer {TOKEN_FILE.read_text(encoding='utf-8').strip()}"}


class Client(QObject):
    event = Signal(dict)
    online = Signal(bool)
    _call = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.socket, self.closing = None, threading.Event()
        self._call.connect(lambda done, result: done(result))

    def start(self, hwnd: int) -> None:
        threading.Thread(target=self._listen, args=(hwnd,), daemon=True).start()

    def _listen(self, hwnd: int) -> None:
        while not self.closing.is_set():
            try:
                with connect(f"ws://{ADDRESS}/ws", additional_headers=_headers(), proxy=None) as socket:
                    self.socket = socket
                    socket.send(json.dumps({"type": "hello", "hwnd": hwnd}))
                    self.online.emit(True)
                    for message in socket:
                        self.event.emit(json.loads(message))
            except (OSError, WebSocketException):
                pass
            self.socket = None
            if not self.closing.is_set():
                self.online.emit(False)
                self.closing.wait(1.5)

    def send(self, **message) -> bool:
        try:
            self.socket.send(json.dumps(message))
            return True
        except (AttributeError, OSError, WebSocketException):
            return False

    def request(self, method: str, path: str, done, body=None) -> None:
        """Run a REST call off the UI thread. `done` gets (ok, data) on the UI thread."""
        def work():
            try:
                r = httpx.request(method, f"http://{ADDRESS}{path}", json=body, headers=_headers(),
                                  timeout=40, trust_env=False)
                data = r.json()
                if r.is_error:
                    detail = data.get("detail")
                    data = detail if isinstance(detail, str) else "Some of these settings are not valid."
                result = (not r.is_error, data)
            except (OSError, httpx.HTTPError, ValueError):
                result = (False, "The Lucky AI server is not running.")
            try:
                self._call.emit(done, result)
            except RuntimeError:
                pass  # Lucky AI was closed meanwhile
        threading.Thread(target=work, daemon=True).start()

    def quit(self) -> None:
        self.closing.set()
        try:
            httpx.post(f"http://{ADDRESS}/api/shutdown", headers=_headers(), timeout=3, trust_env=False)
        except (OSError, httpx.HTTPError):
            pass
