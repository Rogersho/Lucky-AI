import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import config
from server.app import create_app
from tests.conftest import REAL_GET_KEY
from server.providers import Blocked, Call, Result
from server.providers.gemini import GeminiSession
from server.providers.openai_compat import KEEP_IMAGES, OpenAICompatSession


@pytest.fixture
def api(monkeypatch):
    keys = {}
    monkeypatch.setattr(config, "get_key", lambda p: keys.get(p, ""))
    monkeypatch.setattr(config, "set_key", keys.__setitem__)
    with TestClient(create_app()) as client:
        yield client, {"Authorization": f"Bearer {config.token()}"}


def test_token_and_origin_are_enforced(api):
    client, auth = api
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers={**auth, "Origin": "https://evil.example"}).status_code == 401
    for headers in ({}, {**auth, "Origin": "https://evil.example"}):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers=headers):
                pass
    with client.websocket_connect("/ws", headers=auth) as ws:
        assert ws.receive_json()["type"] == "state"


def test_switch_provider_and_key_is_never_returned(api):
    client, auth = api
    body = {"label": "Mine", "kind": "openai", "model": "m", "base_url": "https://ai.example/v1"}
    assert client.put("/api/providers/mine", json=body, headers=auth).status_code == 200
    assert client.put("/api/providers/mine/key", json={"key": "secret-1"}, headers=auth).status_code == 200
    assert client.put("/api/active", json={"provider": "mine"}, headers=auth).status_code == 200
    response = client.get("/api/config", headers=auth)
    assert response.json()["active"] == "mine" and response.json()["providers"]["mine"]["has_key"]
    assert "secret-1" not in response.text and "secret-1" not in config.FILE.read_text()
    body["base_url"] = "http://ai.example/v1"
    assert client.put("/api/providers/mine", json=body, headers=auth).status_code == 422


def test_history_is_saved_and_cleared(api):
    client, auth = api
    from server import history
    history.create("open x")
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/history", headers=auth).json()[0]["command"] == "open x"
    assert client.delete("/api/history", headers=auth).json() == [] and history.load() == []


def test_gemini_chains_and_deletes():
    requests, deleted = [], []
    replies = [
        NS(id="a", steps=[NS(type="function_call", id="c1", name="click", arguments={"x": 1, "y": 2})]),
        NS(id="b", steps=[NS(type="model_output", content=[NS(type="text", text="Done.")])]),
    ]
    client = NS(interactions=NS(create=lambda **k: (requests.append(k), replies.pop(0))[1],
                                delete=lambda i, **k: deleted.append(i)))
    s = GeminiSession({"model": "g"}, "k", client)
    turn = s.send("hi", b"img")
    assert turn.calls == [Call("c1", "click", {"x": 1, "y": 2})]
    assert s.reply([Result(turn.calls[0], {})], b"img").text == "Done."
    assert "previous_interaction_id" not in requests[0] and requests[1]["previous_interaction_id"] == "a"
    assert requests[1]["input"][0]["call_id"] == "c1"
    images = [requests[0]["input"][1], requests[1]["input"][0]["result"][1]]
    assert all(i["mime_type"] == "image/png" for i in images)
    s.close()
    assert deleted == ["a", "b"]


def test_gemini_retries_a_timeout_once():
    class ReadTimeout(Exception):
        pass
    tries = []

    def create(**k):
        tries.append(1)
        if len(tries) == 1:
            raise ReadTimeout()
        return NS(id="a", steps=[NS(type="model_output", content=[NS(type="text", text="ok")])])
    client = NS(interactions=NS(create=create))
    assert GeminiSession({"model": "g"}, "k", client).send("hi", b"i").text == "ok" and len(tries) == 2


def test_openai_keeps_only_recent_screenshots():
    message = NS(content="ok", tool_calls=None, model_dump=lambda **k: {"role": "assistant", "content": "ok"})
    client = NS(chat=NS(completions=NS(create=lambda **k: NS(choices=[NS(message=message)]))))
    s = OpenAICompatSession({"model": "m"}, "k", client)
    for _ in range(6):
        s.send("hi", b"img")
    assert json.dumps(s.messages).count("image_url\": {") == KEEP_IMAGES


def test_gemini_scan_is_off_for_one_retry_only():
    class BadRequest(Exception):
        status_code = 400
    scans = []

    def create(**k):
        scans.append(k["tools"][0]["enable_prompt_injection_detection"])
        if len(scans) == 1:
            raise BadRequest("Request blocked due to safety violations (harmful content).")
        return NS(id="a", steps=[NS(type="model_output", content=[NS(type="text", text="ok")])])
    s = GeminiSession({"model": "g"}, "k", NS(interactions=NS(create=create)))
    with pytest.raises(Blocked):
        s.send("hi", b"i")
    assert s.retry_blocked().text == "ok"
    s.send("next", b"i")
    assert scans == [True, False, True]


def test_settings_are_checked_and_merged(api):
    client, auth = api
    put = lambda **body: client.put("/api/settings", json=body, headers=auth)
    assert put(speed="slow").json()["speed"] == "slow" and config.settings()["mode"] == "careful"
    for bad in ({"speed": "x"}, {"folder": "relative"}, {"key_stop": "a"}, {"key_stop": "ctrl+alt+p"}, {"day_cost": -1}):
        assert put(**bad).status_code == 422
    assert put(private_apps=["My Bank"]).status_code == 200
    from server import private
    assert private.is_private("my bank - chrome") and not private.is_private("Notepad")


def test_every_new_address_needs_the_token(api):
    client, _ = api
    for route in client.app.routes:
        for method in getattr(route, "methods", None) or []:
            path = route.path.replace("{task}", "1").replace("{row}", "1").replace("{name}", "facts") \
                .replace("{provider_id}", "gemini").replace("{day}", "")
            if path.startswith("/api") and method != "HEAD":
                assert client.request(method, path).status_code == 401, (method, path)


def test_key_saved_under_the_old_name_is_moved(monkeypatch):
    monkeypatch.setattr(config, "get_key", REAL_GET_KEY)
    saved = {("Teta", "gemini"): "k"}
    monkeypatch.setattr(config.keyring, "get_password", lambda s, p: saved.get((s, p)))
    monkeypatch.setattr(config.keyring, "set_password", lambda s, p, k: saved.__setitem__((s, p), k))
    monkeypatch.setattr(config.keyring, "delete_password", lambda s, p: saved.pop((s, p)))
    assert config.get_key("gemini") == "k"
    assert saved == {("Lucky AI", "gemini"): "k"}
    config.set_key("gemini", "")
    assert config.get_key("gemini") == "" and not saved


def test_a_lesson_is_reviewed_and_saved(api):
    client, head = api
    body = {"name": "Greet", "command": "Greet someone", "steps": ["In A: type [person]", " "], "parts": []}
    assert client.post("/api/record/save", json=body, headers=head).status_code == 200
    saved = client.get("/api/lists/saved", headers=head).json()[0]
    assert saved["command"] == "Greet someone [person]" and saved["plan"]["shown"] == ["In A: type [person]"]
    assert client.post("/api/record/stop?keep=false", headers=head).json() == {"steps": []}


def test_telegram_needs_the_token_and_never_shows_it(api, monkeypatch):
    client, auth = api
    assert client.get("/api/telegram").status_code == 401 and client.put("/api/telegram", json={"key": "x"}).status_code == 401
    assert client.get("/api/telegram", headers=auth).json()["on"] is False
    assert client.put("/api/telegram", json={"key": "hello"}, headers=auth).status_code == 422
    assert client.delete("/api/telegram?token=true", headers=auth).json()["has_token"] is False
