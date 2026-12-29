import copy

import pytest

from server import config


REAL_GET_KEY = config.get_key


@pytest.fixture(autouse=True)
def own_folder(monkeypatch, tmp_path):
    """No test may touch the user's real settings, memory, keys or Documents."""
    data = tmp_path / "data"
    monkeypatch.setattr(config, "DATA", data)
    monkeypatch.setattr(config, "FILE", data / "config.json")
    monkeypatch.setattr(config, "TOKEN_FILE", data / "token")
    default = copy.deepcopy(config.DEFAULT)
    default["settings"].update(folder=str(tmp_path / "Tasks"), countdown=0)
    monkeypatch.setattr(config, "DEFAULT", default)
    monkeypatch.setattr(config, "get_key", lambda _: "k")
    return tmp_path
