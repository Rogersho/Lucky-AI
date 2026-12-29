"""Settings on disk. API keys are kept in Windows Credential Manager, never in this file."""
import copy
import ctypes
import json
import os
import re
import secrets
from pathlib import Path

import keyring

DATA = Path(os.environ.get("LUCKY_AI_DATA") or Path(__file__).resolve().parent.parent / "data")
FILE, TOKEN_FILE = DATA / "config.json", DATA / "token"
HOST, PORT = "127.0.0.1", int(os.environ.get("LUCKY_AI_PORT", "8765"))
SERVICE = "Lucky AI"
OLD_SERVICE = "Teta"  # the app's first name; keys saved under it are moved when read

DEFAULT = {
    "active": "gemini",
    "settings": {
        "folder": "",             # checklists and reports; empty = Documents\\Lucky AI\\Tasks
        "task_minutes": 60,       # after this much working time it asks before going on
        "task_cost": 0.50,        # dollars, the same for cost
        "day_cost": 1.00,
        "mode": "careful",        # careful: ask for everything risky, serious: only for serious things
        "speed": "normal",        # slow, normal, fast
        "border": True, "labels": True, "keys": True, "countdown": 3,
        "key_stop": "ctrl+alt+x", "key_pause": "ctrl+alt+p",
        "private_apps": [],       # names of apps and sites it may never look at
        "brain_provider": "", "brain_model": "",  # plans and checks; empty = the same AI that clicks
        "cat_size": 1.0,
    },
    "providers": {
        "gemini": {"label": "Google Gemini", "kind": "gemini", "model": "gemini-helium", "needs_key": True},
        "openai": {"label": "OpenAI", "kind": "openai", "model": "",
                   "base_url": "https://api.openai.com/v1", "needs_key": True},
        "openrouter": {"label": "OpenRouter", "kind": "openai", "model": "",
                       "base_url": "https://openrouter.ai/api/v1", "needs_key": True},
        "local": {"label": "Local (Ollama)", "kind": "openai", "model": "",
                  "base_url": "http://localhost:11434/v1", "needs_key": False},
    },
}


def token() -> str:
    DATA.mkdir(parents=True, exist_ok=True)
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def load() -> dict:
    if not FILE.exists():
        return copy.deepcopy(DEFAULT)
    data = json.loads(FILE.read_text(encoding="utf-8"))
    data["settings"] = {**DEFAULT["settings"], **data.get("settings", {})}
    data.pop("max_steps", None)
    return data


def settings() -> dict:
    return load()["settings"]


def tasks_folder() -> Path:
    chosen = settings()["folder"].strip()
    if chosen:
        return Path(chosen)
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)  # Documents, wherever it is
    return Path(buffer.value) / "Lucky AI" / "Tasks"


def save(config: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    temp = FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(FILE)


def valid_id(provider_id: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", provider_id))


def get_key(provider_id: str) -> str:
    key = keyring.get_password(SERVICE, provider_id)
    if not key and (key := keyring.get_password(OLD_SERVICE, provider_id)):
        keyring.set_password(SERVICE, provider_id, key)
        keyring.delete_password(OLD_SERVICE, provider_id)
    return key or ""


def set_key(provider_id: str, key: str) -> None:
    if key:
        keyring.set_password(SERVICE, provider_id, key)
    elif get_key(provider_id):
        keyring.delete_password(SERVICE, provider_id)
