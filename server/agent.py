"""Runs the tasks: which one goes next, which one has the mouse, and where the user's words go."""
import logging
import threading
import time

from . import config, cost, history, planner, providers
from .actions import Desktop
from .checklist import parts_from
from .job import Job
from .record import Recorder, draft
from .win import screen

log = logging.getLogger("lucky_ai.agent")
TOGETHER = 3   # tasks without the mouse that may run at the same time
COMMANDS = {"stop": "stop", "pause": "pause", "stop it": "stop", "stop everything": "stop"}


class Agent:
    def __init__(self, emit, desktop=Desktop, capture=screen.capture, make_session=providers.create_session,
                 think=providers.think):
        self.emit = emit                  # emit(dict): sends an event to every connected UI
        self.make_desktop, self.capture, self.make_session, self.think = desktop, capture, make_session, think
        self.lock = threading.RLock()
        self.jobs: dict[int, Job] = {}
        self.approve_all = False          # the user's choice for this conversation only
        self.overlay_hwnd = 0
        self.closing = False
        self.holder: Job | None = None    # the one task that has the mouse
        self.manual: list[int] = []       # the order the user chose
        self.closers: list[threading.Thread] = []
        self.recorder: Recorder | None = None
        self.scheduler = None
        self.telegram = None              # the user's phone, when it is linked
        self.files: dict[str, int] = {}   # file -> the task that may change it

    # State for the UI
    @property
    def running(self) -> bool:
        return bool(self.jobs)

    def ordered(self) -> list[Job]:
        def key(job):
            place = self.manual.index(job.id) if job.id in self.manual else len(self.manual)
            plan = job.plan
            return (place, (plan.deadline if plan else "") or "9999", -(plan.importance if plan else 2), job.id)
        with self.lock:
            return sorted(self.jobs.values(), key=key)

    @staticmethod
    def reason(job, manual) -> str:
        if job.id in manual:
            return "Your order"
        if job.plan and job.plan.deadline:
            return f"Deadline {job.plan.deadline[:16].replace('T', ' ')}"
        if job.plan and job.plan.importance != 2:
            return "Important" if job.plan.importance == 3 else "Can wait"
        return "Added in this order"

    def snapshot(self) -> dict:
        quiet = self.telegram.quiet if self.telegram else {}
        jobs = [j for j in self.ordered() if j.id not in quiet]  # a chat on the phone is not shown on the PC
        for job in jobs:
            job.why = self.reason(job, self.manual)
        pending = next((j.pending for j in jobs if j.pending), None)
        return {"type": "state", "running": bool(jobs), "pending": pending, "approve_all": self.approve_all,
                "tasks": [j.view() for j in jobs], "today": history.today()}

    def changed(self, job: Job) -> None:
        job.why = self.reason(job, self.manual)
        self.emit({"type": "task", "task": job.id, "view": job.view()})

    def describe_running(self, me: Job) -> str:
        return "\n".join(f"- task {j.id}: {j.text[:200]} ({j.state}, {j.note})" for j in self.ordered() if j is not me)

    # Commands from the UI
    def start(self, text: str, plan: planner.Plan | None = None, resume: dict | None = None,
              away: bool = False, schedule_id: int = 0) -> Job:
        if self.recorder and self.recorder.on:
            self.stop_recording()  # Lucky AI's own clicks are not a lesson
        with self.lock:
            job = Job(self, text, plan, resume, away=away, schedule_id=schedule_id)
            self.jobs[job.id] = job
        self.emit({"type": "started", "task": job.id, "text": text})
        job.thread.start()
        return job

    def start_unattended(self, text: str, title: str = "", schedule_id: int = 0) -> Job:
        """Start a task in safe unattended mode (no blocking approvals; risky steps go into the report)."""
        return self.start(text, away=True, schedule_id=schedule_id)

    def say(self, text: str, task: int = 0) -> None:
        """A chat message: an answer to an open question, a change to a task, or a new request."""
        job = self.jobs.get(task)
        with self.lock:
            asking = [job] if job else list(self.jobs.values())
            asking = next((j for j in asking if j.pending and j.pending["type"] in ("plan", "question")), None)
        if asking:
            self.emit({"type": "reply", "task": asking.id, "text": text})
            asking.answer(asking.pending["id"], text=text)
        elif job:
            self.emit({"type": "reply", "task": job.id, "text": text})
            job.tell(text)
        elif self.jobs and COMMANDS.get(text.strip(" .!").lower()) == "stop":
            self.stop()
        elif self.jobs and COMMANDS.get(text.strip(" .!").lower()) == "pause":
            self.pause(True)
        elif saved := next((s for s in history.rows("saved") if s["name"].lower() == text.strip().lower()), None):
            self.run_saved(saved, {})
        else:
            self.start(text)

    def answer(self, pending_id: str, **reply) -> None:
        for job in list(self.jobs.values()):
            if job.answer(pending_id, **reply):
                return

    def approve(self, pending_id: str, ok: bool, always: bool = False, trust: bool = False) -> None:
        for job in list(self.jobs.values()):
            pending = job.pending
            if pending and pending["type"] == "approval":
                job.answer(pending_id, ok=ok, always=always, trust=trust)

    def agree(self, pending_id: str) -> None:
        self.answer(pending_id, text="yes")

    def stop(self, task: int = 0, interactive_only: bool = False) -> None:
        for job in list(self.jobs.values()):
            if interactive_only and job.away:
                continue
            if not task or job.id == task:
                job.stop()

    def pause(self, on: bool, task: int = 0) -> None:
        for job in list(self.jobs.values()):
            if not task or job.id == task:
                job.pause(on)

    def toggle_pause(self) -> None:
        self.pause(not any(j.paused.is_set() for j in list(self.jobs.values())))

    def reorder(self, ids: list[int]) -> None:
        self.manual = [i for i in ids if i in self.jobs]
        self.emit(self.snapshot())

    def set_approve_all(self, on: bool) -> None:
        self.approve_all = on
        for job in list(self.jobs.values()):
            job.trusted = on
        self.emit({"type": "approve_all", "on": on})

    def new_conversation(self) -> None:
        if not self.running:
            history.forget()
            self.set_approve_all(False)

    def resume(self, task: int) -> bool:
        with self.lock:
            saved = history.get(task)
            if task in self.jobs or not saved or not saved["plan"].get("parts"):
                return False
            history.update(task, outcome="working")
            self.start(saved["command"], resume=saved)
            return True

    def run_saved(self, saved: dict, answers: dict[str, str]) -> None:
        command, data = planner.fill(saved["command"], answers), planner.fill(saved["plan"], answers)
        missing = planner.blanks(command)
        if missing:
            self.emit({"type": "blanks", "saved": saved["id"], "name": saved["name"], "blanks": missing})
            return
        history.used_saved(saved["id"])
        parts = parts_from(data["parts"])
        for part in parts:
            part.done, part.proof, part.result, part.fails = False, "", "", 0
        self.start(command, planner.Plan(
            "large" if len(parts) > 1 else data.get("kind", "large"), f"Saved task: {saved['name']}. Shall I start?",
            saved["name"], data.get("app", ""), data.get("screen", True),
            [*data.get("contacts", []), *answers.values()], parts=parts, shown=data.get("shown", [])))

    # Teach by showing
    def record(self) -> bool:
        with self.lock:
            if self.jobs or self.recorder and self.recorder.on:
                return False
            self.recorder = Recorder(self._recorded)
            self.recorder.start()
        self._recorded()
        return True

    def _recorded(self) -> None:
        r = self.recorder
        self.emit({"type": "recording", "on": r.on, "count": len(r.steps), "last": r.steps[-1] if r.steps else ""})

    def stop_recording(self) -> list[str]:
        steps = self.recorder.stop() if self.recorder else []
        self.recorder = None
        self.emit({"type": "recording", "on": False, "count": len(steps), "last": ""})
        return steps

    def draft(self, steps: list[str]) -> dict:
        settings, key = self.brain()

        def think(system, text, images):
            turn = self.think(settings, key, system, text, images)
            history.add_usage(0, turn.tokens, cost.price(settings["model"], turn.tokens))
            return turn.text
        return draft(think, steps)

    # Used by the tasks
    def redirect(self, job: Job, plan: planner.Plan) -> tuple[str, str]:
        """The message belongs to another task."""
        if plan.kind == "change":
            others = [j for j in self.ordered() if j is not job]
            other = self.jobs.get(plan.task) if plan.task != job.id else None
            other = other or (others[0] if others else None)
            if not other:
                return "chat", plan.reply or "Nothing is running now. Tell me the whole task and I'll start it."
            other.tell(job.text)
            return "chat", f"I told the running task: {other.plan.title if other.plan else other.text[:60]}"
        candidates = [t["id"] for t in history.unfinished() if t["id"] != job.id]
        wanted = plan.task if plan.task in candidates else (candidates or [0])[0]
        if wanted and self.resume(wanted):
            return "chat", "I'll continue from the first part that is not finished."
        return "chat", "I did not find an unfinished task to continue."

    def wait_turn(self, job: Job) -> None:
        """Tasks that need no mouse can run together. The others wait in take_screen."""
        while True:
            with self.lock:
                # Only a task that started earlier counts. Two tasks planned at once could each name the other.
                earlier = list(self.jobs)
                earlier = earlier[:earlier.index(job.id)] if job.id in earlier else []
                before = self.jobs[job.plan.after] if job.plan.after in earlier else None
                direct = [j for j in self.jobs.values() if j.state in ("working", "thinking", "paused", "needs")
                          and j.work_began and not j.has_screen and j is not job]
                if not before and (job.plan.screen or len(direct) < TOGETHER):
                    return
                note = f"Waiting for: {before.text[:50]}" if before else "Waiting for a free place"
            if job.state != "queued" or job.note != note:
                job.show("queued", note)
            self._idle(job)

    def take_screen(self, job: Job) -> None:
        note = job.note
        while True:
            with self.lock:
                waiting = [j for j in self.ordered() if getattr(j, "wants_screen", False) and j is not job]
                job.wants_screen = True
                first = next((j for j in self.ordered() if j in (*waiting, job)), job)
                if (self.holder is None or self.holder.done) and first is job:
                    self.holder, job.wants_screen = job, False
                    job.show("working", note)
                    return
            if job.state != "queued":
                job.show("queued", "Waiting for the mouse")
            self._idle(job)

    def release_screen(self, job: Job) -> None:
        with self.lock:
            if self.holder is job:
                self.holder = None

    @staticmethod
    def _idle(job: Job) -> None:
        start = time.monotonic()
        try:
            job.rest()
            job.stopping.wait(0.15)
        finally:
            job.waited += time.monotonic() - start

    def lock_file(self, job: Job, path: str) -> None:
        """Two tasks never change the same file at the same time."""
        key, end = path.lower(), time.monotonic() + 60
        while True:
            with self.lock:
                owner = self.files.get(key)
                if owner is None or owner == job.id or owner not in self.jobs:
                    self.files[key] = job.id
                    return
            if time.monotonic() > end:
                raise ValueError("Another task is using this file. Do something else first, then try again.")
            self._idle(job)

    def finished(self, job: Job, outcome: str, message: str) -> None:
        with self.lock:
            self.jobs.pop(job.id, None)
            self.files = {f: t for f, t in self.files.items() if t != job.id}
            if self.holder is job:
                self.holder = None
        self.emit({"type": "task", "task": job.id, "view": job.view()})
        self.emit({"type": "finished", "task": job.id, "outcome": outcome, "text": message,
                   "file": str(job.list.path or "") if job.list else "", "state": job.state,
                   "can_undo": bool(history.changes(job.id)), "today": history.today()})

    def wake(self) -> None:
        pass  # waiting tasks look again by themselves every 0.15 seconds

    # The AI models
    @staticmethod
    def fast() -> tuple[dict, str]:
        cfg = config.load()
        return cfg["providers"][cfg["active"]], config.get_key(cfg["active"])

    @staticmethod
    def brain() -> tuple[dict, str]:
        """The model that plans and checks. The same as the fast one unless the user chose another."""
        cfg = config.load()
        name = cfg["settings"]["brain_provider"] or cfg["active"]
        name = name if name in cfg["providers"] else cfg["active"]
        settings = dict(cfg["providers"][name])
        settings["model"] = cfg["settings"]["brain_model"] or settings["model"]
        return settings, config.get_key(name)

    def model(self) -> str:
        return self.fast()[0]["model"]

    def new_session(self, screen_on: bool):
        settings, key = self.fast()
        return self.make_session(settings, key, screen_on)

    def close_session(self, session) -> None:
        """Deletes the stored conversation at the AI provider, in the background."""
        def close():
            try:
                session.close()
            except Exception as error:
                log.warning("Closing the AI session failed: %s", type(error).__name__)
                self.emit({"type": "notice", "text": providers.explain(error)})
        thread = threading.Thread(target=close, daemon=True)
        thread.start()
        self.closers = [t for t in self.closers if t.is_alive()] + [thread]

    def shutdown(self) -> None:
        self.closing = True
        if self.scheduler:
            self.scheduler.stop()
        if self.recorder:
            self.stop_recording()
        jobs = list(self.jobs.values())
        self.stop()
        for job in jobs:
            job.thread.join(5)
        for thread in self.closers:
            thread.join(20)
