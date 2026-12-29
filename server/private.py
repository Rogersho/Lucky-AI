"""Apps and sites the user marked as private. They are never read, listed, opened or photographed."""
from . import config


def _names() -> list[str]:
    return [n.strip().lower() for n in config.settings()["private_apps"] if n.strip()]


def is_private(*texts: str) -> bool:
    """Any of the texts: a window title, a program name, a web address."""
    names = _names()
    return bool(names) and any(n in t.lower() or n.replace(" ", "") in t.lower() for n in names for t in texts if t)
