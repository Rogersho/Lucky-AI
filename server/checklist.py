"""The checklist of one task: a normal text file the user can open and change, plus a copy in the memory."""
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import config

ITEM = re.compile(r"^\s*\[(.?)\]\s*(?:(\d+)\.\s*)?(\S.*?)\s*$")
DONE_WHEN = re.compile(r"^\s*Done when:\s*(.*?)\s*$", re.I)


@dataclass
class Part:
    title: str
    done_when: str = ""
    check: dict = field(default_factory=dict)   # something Windows can confirm directly
    role: str = "execute"                       # research, create or execute
    done: bool = False
    proof: str = ""
    result: str = ""                            # what later parts need to know
    fails: int = 0


def parts_from(data: list[dict]) -> list[Part]:
    known = Part.__dataclass_fields__
    return [Part(**{k: v for k, v in item.items() if k in known}) for item in data]


def to_data(parts: list[Part]) -> list[dict]:
    return [asdict(p) for p in parts]


class Checklist:
    def __init__(self, title: str, goal: str, parts: list[Part], path: str = ""):
        self.title, self.goal, self.parts = title, goal, parts
        self.path = Path(path) if path else None
        self.status = "waiting to start"
        self.warning = ""
        self.written = ""
        self.edited: list[str] = []  # the user's changes that nobody has looked at yet

    def create_file(self) -> None:
        folder = config.tasks_folder()
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", self.title).strip(" .")[:60] or "Task"
        stamp = datetime.now().strftime("%Y-%m-%d %H.%M")
        path, n = folder / f"{stamp} {name}.txt", 2
        while path.exists():
            path, n = folder / f"{stamp} {name} ({n}).txt", n + 1
        self.path = path
        self.save()

    @property
    def current(self) -> int | None:
        return next((i for i, p in enumerate(self.parts) if not p.done), None)

    @property
    def count(self) -> str:
        return f"{sum(p.done for p in self.parts)} of {len(self.parts)}"

    def text(self) -> str:
        now = self.current
        lines = [f"TASK: {' '.join(self.goal.split())}", f"STATUS: {self.count} done, {self.status}",
                 f"NEXT: {self.parts[now].title if now is not None else 'nothing, all parts are ticked'}", ""]
        for i, part in enumerate(self.parts, 1):
            lines.append(f"[{'x' if part.done else ' '}] {i}. {part.title}")
            lines.append(f"       Done when: {part.done_when}")
            if part.proof:
                lines.append(f"       Proof: {part.proof}")
        lines += ["", "You can change, add or remove unticked parts while Lucky AI works.",
                  "Only Lucky AI's checker can tick a part."]
        return "\n".join(lines) + "\n"

    def save(self) -> None:
        if not self.path:
            return
        self._merge()  # never write over something the user just changed
        text = self.text()
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(text, encoding="utf-8-sig")
            temp.replace(self.path)
            self.written, self.warning = text, ""
        except OSError:  # open in Word, or the disk is full: the memory still has the list
            self.warning = "The checklist file could not be saved."

    def sync(self) -> list[str]:
        """Read the user's changes. Returns the titles that are new or different."""
        if self._merge():
            self.save()
        edited, self.edited = self.edited, []
        return edited

    def _merge(self) -> bool:
        if not self.path or not self.written:
            return False
        try:
            text = self.path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return False
        if text == self.written:
            return False
        self.written = text
        found: list[Part] = []
        for line in text.splitlines():
            if item := ITEM.match(line):
                found.append(Part(item[3]))
            elif (when := DONE_WHEN.match(line)) and found:
                found[-1].done_when = when[1]
        if not found:
            return False  # emptied or damaged: keep working from memory
        old = {p.title: p for p in self.parts}
        result, changed = [p for p in self.parts if p.done], []  # finished work stays, whatever the file says
        done = {p.title for p in result}
        for part in found:
            if part.title in done:
                continue
            known = old.get(part.title)
            if known and (known.done_when == part.done_when or not part.done_when):
                result.append(known)
            else:
                part.done_when = part.done_when or f"'{part.title}' is really finished"
                result.append(part)
                changed.append(part.title)
        self.parts = result
        self.edited += changed
        return True
