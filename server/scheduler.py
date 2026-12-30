"""Background scheduler: runs recurring or delayed tasks even when the user is away."""
import logging
import re
import threading
from datetime import datetime, timedelta

from . import history

log = logging.getLogger("lucky_ai.scheduler")
KINDS = {"once", "interval", "daily"}
HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def compute_next(kind: str, spec: str, now: datetime | None = None) -> str:
    """Compute the next local ISO timestamp for a schedule, or raise ValueError if invalid."""
    now = (now or datetime.now()).replace(microsecond=0)
    kind = kind.strip().lower()
    spec = spec.strip()
    if kind == "once":
        try:
            target = datetime.fromisoformat(spec)
        except ValueError as error:
            raise ValueError("Use an ISO date and time such as 2026-12-30T09:00.") from error
        return target.replace(microsecond=0).isoformat(timespec="seconds")
    if kind == "interval":
        try:
            minutes = int(spec)
        except ValueError as error:
            raise ValueError("Interval must be a number of minutes (5 to 10080).") from error
        if not 1 <= minutes <= 10080:
            raise ValueError("Interval must be between 1 and 10080 minutes.")
        return (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    if kind == "daily":
        match = HHMM.fullmatch(spec)
        if not match:
            raise ValueError("Daily time must be HH:MM in 24-hour format, such as 09:00.")
        hour, minute = int(match[1]), int(match[2])
        target = now.replace(hour=hour, minute=minute, second=0)
        if target <= now:
            target += timedelta(days=1)
        return target.isoformat(timespec="seconds")
    raise ValueError(f"Unknown schedule kind: {kind}")


def create_schedule(name: str, command: str, kind: str, spec: str, away: bool = True, now: datetime | None = None) -> dict:
    next_run = compute_next(kind, spec, now)
    schedule_id = history.add_schedule(name, command, kind.strip().lower(), spec.strip(), next_run, away)
    return history.get_schedule(schedule_id)


class Scheduler:
    """Polls due schedules in the background and starts them via the Agent."""

    def __init__(self, agent, poll_seconds: float = 15.0):
        self.agent = agent
        self.poll = poll_seconds
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True, name="lucky-scheduler")

    def start(self) -> None:
        if not self.thread.is_alive():
            self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        if self.thread.is_alive():
            self.thread.join(3)

    def tick(self, now: datetime | None = None) -> list[int]:
        """Run any due schedules once. Returns list of started job IDs."""
        current = (now or datetime.now()).replace(microsecond=0)
        now_iso = current.isoformat(timespec="seconds")
        started = []
        for item in history.due_schedules(now_iso):
            if self.stopping.is_set():
                break
            try:
                if item["kind"] == "once":
                    history.update_schedule(item["id"], enabled=False, next_run="", last_run=now_iso)
                else:
                    nxt = compute_next(item["kind"], item["spec"], current)
                    history.update_schedule(item["id"], next_run=nxt, last_run=now_iso)
                job = self.agent.start_unattended(item["command"], title=item["name"], schedule_id=item["id"])
                started.append(job.id)
                log.info("Started scheduled task #%s (%s) as job %s", item["id"], item["name"], job.id)
            except Exception as error:
                log.warning("Scheduled task #%s failed to start: %s", item["id"], type(error).__name__)
        return started

    def _loop(self) -> None:
        while not self.stopping.wait(self.poll):
            try:
                self.tick()
            except Exception as error:
                log.warning("Scheduler tick failed: %s", type(error).__name__)
