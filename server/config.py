"""Settings on disk. API keys are kept in Windows Credential Manager, never in this file."""
import copy
import json
import os
import re
import secrets
from pathlib import Path

import keyring

DATA = Path(__file__).resolve().parent.parent / "data"
FILE, TOKEN_FILE = DATA / "config.json", DATA / "token"
HOST, PORT = "127.0.0.1", int(os.environ.get("LUCKY_AI_PORT", "8765"))
SERVICE = "Lucky AI"
OLD_SERVICE = "Teta"  # the app's first name; keys saved under it are moved when read

DEFAULT = {
    "active": "gemini",
    "max_steps": 50,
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
    DATA.mkdir(exist_ok=True)
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def load() -> dict:
    if not FILE.exists():
        return copy.deepcopy(DEFAULT)
    return json.loads(FILE.read_text(encoding="utf-8"))


def save(config: dict) -> None:
    DATA.mkdir(exist_ok=True)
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
