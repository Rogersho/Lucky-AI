"""Lucky AI's memory: recent tasks, step by step, kept only on this computer.

Saved after every step, so an interrupted task can be continued even after a crash or restart."""
import json
from datetime import datetime

from . import config

LIMIT = 50
REMEMBER = 6       # tasks given to the AI
DETAILED = 2       # of those, how many include their steps


def _file():
    return config.DATA / "history.json"


def load() -> list[dict]:
    """Newest first."""
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    config.DATA.mkdir(exist_ok=True)
    temp = _file().with_suffix(".tmp")
    temp.write_text(json.dumps(items[:LIMIT], ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(_file())


def record(event: dict) -> None:
    """Follow the agent's events. A task counts as interrupted until it reports how it ended."""
    kind = event["type"]
    if kind == "started":
        _save([{"time": datetime.now().isoformat(timespec="seconds"), "command": event["text"],
                "outcome": "interrupted", "answer": "", "steps": []}, *load()])
        return
    if kind not in ("step", "step_done", "finished", "plan", "plan_shown", "plan_closed", "reply",
                    "auto_approved"):
        return
    items = load()
    if not items:
        return
    task = items[0]
    steps = task.setdefault("steps", [])
    if kind == "auto_approved":
        # Goes before the step it belongs to, so the step keeps its place as the latest one.
        steps.insert(max(len(steps) - 1, 0), f"[approved automatically] {event['text']}")
    elif kind == "step":
        steps.append(f"[not finished] {event['action']}: {event['text']}")
    elif kind == "step_done" and steps:
        steps[-1] = steps[-1].replace("[not finished]", "[ok]" if event["ok"] else "[failed]", 1)
    elif kind in ("plan", "plan_shown"):
        steps.append(f"[plan] {event['text']}")
    elif kind == "plan_closed" and event["agreed"]:
        steps.append("[user agreed to the plan]")
    elif kind == "reply":
        steps.append(f"[user replied] {event['text']}")
    elif kind == "finished":
        task["outcome"], task["answer"] = event["outcome"], event["text"]
    _save(items)


def forget() -> None:
    """Start a new conversation: keep the list for the user, but stop giving these tasks to the AI."""
    items = load()
    for item in items:
        item["forgotten"] = True
    if items:
        _save(items)


def clear() -> None:
    _file().unlink(missing_ok=True)


def notes(skip_current: bool = True) -> str:
    """The memory given to the AI, oldest first so the last entry is the latest task."""
    items = [i for i in load()[1 if skip_current else 0:] if not i.get("forgotten")][:REMEMBER]
    lines = []
    for index, item in reversed(list(enumerate(items))):
        lines.append(f"- {item['time'][:16]} | asked: {item['command'][:500]} | {item['outcome']}"
                     + (f" | {item['answer'][:300]}" if item["answer"] else ""))
        if index < DETAILED:
            lines += [f"    {s[:200]}" for s in item.get("steps", [])[-20:]]
    return "\n".join(lines)
