"""The loop: look at the screen, ask the AI for a step, get approval if needed, do it, repeat."""
import logging
import re
import threading
import uuid

from . import config, history, providers, safety
from .actions import KEY_ACTIONS, ActionError, Desktop, Stopped, keys_of
from .win import screen, uia, windows

log = logging.getLogger("lucky_ai.agent")
APPROVAL_TIMEOUT = 300
PLAN_TIMEOUT = 1800
LOOK_ONLY = {"wait", "take_screenshot", "list_controls", "list_open"}  # allowed before the user agrees
AGREED = re.compile(r"(yes|yeah|yep|ok|okay|sure|go|go ahead|do it|start|proceed|yes please|yes do it|"
                    r"oui|d'accord|vas-y|yego|sawa|komeza)[\s.!]*", re.I)
SETTLE = 0.7
QUIET = {"wait", "take_screenshot", "list_controls", "list_open"}


class Denied(Exception):
    pass


class Agent:
    def __init__(self, emit, desktop=Desktop, capture=screen.capture, make_session=providers.create_session,
                 talk_first=True):
        self.emit = emit                  # emit(dict): sends an event to every connected UI
        self.make_desktop, self.capture, self.make_session = desktop, capture, make_session
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.session, self.session_key = None, None
        self.pending: dict | None = None  # the approval being waited on
        self.answer = threading.Event()
        self.approved = False
        self.talk_first, self.agreed = talk_first, False
        self.approve_all = False          # the user's choice for this conversation only
        self.reply = ""                   # what the user wrote back about a plan
        self.overlay_hwnd = 0
        self.briefed = None  # the session that already has the memory notes

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def snapshot(self) -> dict:
        return {"type": "state", "running": self.running, "pending": self.pending,
                "approve_all": self.approve_all}

    # Commands from the UI
    def start(self, text: str) -> None:
        with self.lock:
            if self.running:
                raise RuntimeError("Lucky AI is still finishing the last step. Try again in a moment.")
            self.stop_event = threading.Event()
            self.agreed = not self.talk_first
            self.thread = threading.Thread(target=self._run, args=(text, self.stop_event), daemon=True)
            self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.answer.set()

    def approve(self, approval_id: str, ok: bool) -> None:
        with self.lock:
            if self.pending and self.pending["type"] == "approval" and self.pending["id"] == approval_id and not self.answer.is_set():
                self.approved = ok
                self.answer.set()

    def say(self, text: str) -> None:
        """A chat message: an answer to the open plan, or else a new request."""
        with self.lock:
            if self.pending and self.pending["type"] == "plan" and not self.answer.is_set():
                self.reply = text
                self.emit({"type": "reply", "text": text})
                self.answer.set()
                return
        self.start(text)

    def set_approve_all(self, on: bool) -> None:
        self.approve_all = on
        self.emit({"type": "approve_all", "on": on})

    def agree(self, plan_id: str) -> None:
        with self.lock:
            if self.pending and self.pending["type"] == "plan" and self.pending["id"] == plan_id \
                    and not self.answer.is_set():
                self.reply = "yes"
                self.answer.set()

    def new_conversation(self) -> None:
        if not self.running:
            self._drop_session()
            history.forget()
            self.set_approve_all(False)

    def _drop_session(self, wait=False) -> None:
        session, self.session, self.session_key = self.session, None, None
        if not session:
            return

        def close():
            try:
                session.close()
            except Exception as error:
                log.warning("Closing the AI session failed: %s", type(error).__name__)
                self.emit({"type": "notice", "text": providers.explain(error)})
        thread = threading.Thread(target=close, daemon=True)
        thread.start()
        if wait:
            thread.join(20)

    def shutdown(self) -> None:
        self.stop()
        if self.thread:
            self.thread.join(5)
        self._drop_session(wait=True)

    # The run itself
    def _run(self, text: str, stop: threading.Event) -> None:
        self.emit({"type": "started", "text": text})
        desktop = self.make_desktop(stop, lambda: self.overlay_hwnd)
        outcome, message, keep = "error", "", False
        try:
            with uia.thread_context():
                message = self._loop(text, desktop)
            outcome, keep = "done", True
        except Stopped:
            outcome, message = "stopped", "Stopped."
        except Denied:
            outcome, message = "stopped", "Cancelled. That step was not done."
        except Exception as error:
            # Log the type and place only: messages can contain private text.
            tb = error.__traceback__
            while tb and tb.tb_next:
                tb = tb.tb_next
            where = f"{tb.tb_frame.f_code.co_filename}:{tb.tb_lineno}" if tb else "?"
            log.error("Run failed: %s status=%s at %s", type(error).__name__,
                      getattr(error, "status_code", None), where)
            message = str(error) if isinstance(error, OSError) and not hasattr(error, "status_code") \
                else providers.explain(error)
        finally:
            desktop.release()
            self.pending = None
            if not keep:
                self._drop_session()  # an unanswered action would break the next request
            self.thread = None
            self.emit({"type": "finished", "outcome": outcome, "text": message})

    @staticmethod
    def _ask_ai(call, desktop: Desktop):
        """Wait for the AI without blocking Stop. A late answer is thrown away."""
        box, ready = {}, threading.Event()

        def work():
            try:
                box["turn"] = call()
            except Exception as error:
                box["error"] = error
            ready.set()
        threading.Thread(target=work, daemon=True).start()
        while not ready.wait(0.1):
            desktop.check()
        desktop.check()
        if "error" in box:
            raise box["error"]
        return box["turn"]

    def _next(self, call, session, desktop: Desktop):
        """The AI's next turn. If its safety check refuses the request, the user decides about one retry."""
        if hasattr(session, "approve_all"):
            session.approve_all = self.approve_all
        try:
            return self._ask_ai(call, desktop)
        except providers.Blocked:
            if not hasattr(session, "retry_blocked"):
                raise
        self._confirm("The AI's safety check blocked this request. Try once more without its scan for hidden "
                      "instructions?", screen.foreground().title,
                      "Only approve if you trust what is on your screen now. A page or message there could try "
                      "to mislead Lucky AI. Other approval settings stay the same.", desktop, can_approve_all=False)
        self.emit({"type": "thinking"})
        return self._ask_ai(session.retry_blocked, desktop)

    def _get_session(self):
        cfg = config.load()
        active = cfg["active"]
        settings = cfg["providers"][active]
        key = (active, repr(sorted(settings.items())))
        if self.session and self.session_key != key:
            self._drop_session()
        if not self.session:
            self.session = self.make_session(settings, config.get_key(active))
            self.session_key = key
        return self.session, cfg["max_steps"]

    @staticmethod
    def _briefing(text: str, notes: str) -> str:
        parts = []
        if notes:
            parts.append(f"Notes about earlier tasks, oldest first:\n{notes}")
        parts.append(f"Open now:\n{windows.describe(windows.everything()) or '(nothing)'}")
        parts.append(f"The user's request:\n{text}")
        return "\n\n".join(parts)

    def _loop(self, text: str, desktop: Desktop) -> str:
        session, max_steps = self._get_session()
        # A live session already remembers. A new one, for example after a failure, needs the notes.
        text = self._briefing(text, history.notes() if session is not self.briefed else "")
        self.briefed = session
        shot = self.capture()
        self.emit({"type": "thinking"})
        image = shot.png
        turn = self._next(lambda: session.send(text, image), session, desktop)
        steps = 0
        while turn.calls:
            results, failed = [], False
            for call in turn.calls:
                desktop.check()
                if failed:
                    data = {"error": "Not done, because the step before it has to be handled first."}
                else:
                    steps += 1
                    if steps > max_steps:
                        raise providers.ProviderError(
                            f"Stopped after {max_steps} steps. Try splitting the task into smaller parts.")
                    data = self._step(call, desktop, shot)
                    failed = "error" in data or call.name == "propose_plan" or "plan_agreed" in data
                results.append(providers.Result(call, data))
            desktop.pause(SETTLE)
            shot = self.capture()
            window = screen.foreground()
            for r in results:
                r.data.setdefault("active_window", window.title)
            self.emit({"type": "thinking"})
            batch, image = results, shot.png
            turn = self._next(lambda: session.reply(batch, image), session, desktop)
        return turn.text

    def _step(self, call, desktop: Desktop, shot) -> dict:
        name, args = call.name, call.args
        if name == "propose_plan":
            return self._plan(str(args.get("plan") or "Shall I start?"), desktop)
        if not self.agreed and name not in LOOK_ONLY:
            # The model skipped the plan. Ask the user anyway, and let it look again before acting.
            answer = self._plan(f"I would start with this: {args.get('intent') or name}. Shall I?", desktop)
            return {**answer, "note": "This action was not done yet. Look at the screen, then continue."}
        self.emit({"type": "step", "action": name, "text": str(args.get("intent") or name.replace("_", " "))})
        try:
            ctx = desktop.context(name, args, shot)
            decision = args.get("safety_decision")
            if isinstance(decision, dict) and decision.get("decision") not in (
                    None, "regular", "allowed", "require_confirmation"):
                raise providers.ProviderError("The AI provider's safety check blocked this step.")
            reason = safety.approval_reason(name, args, keys_of(name, args), ctx)
            asked_by_provider = isinstance(decision, dict) and decision.get("decision") == "require_confirmation"
            if reason and self.approve_all and not asked_by_provider:
                self.emit({"type": "auto_approved", "text": reason})
            elif reason:
                self._ask(reason, name, args, ctx, desktop)
                now = desktop.context(name, args, shot)
                if (now.process, now.title, now.target, now.focus) != (
                        ctx.process, ctx.title, ctx.target, ctx.focus):
                    raise ActionError("The screen changed while waiting for approval. Nothing was done. Look again.")
            data = desktop.perform(name, args, shot, ctx)
            self.emit({"type": "step_done", "ok": True, "action": name})
            if isinstance(decision, dict):
                data["safety_acknowledgement"] = True
            if name not in QUIET and name not in KEY_ACTIONS:
                desktop.pause(0.15)
            return data
        except (ActionError, ValueError, TypeError) as error:
            self.emit({"type": "step_done", "ok": False, "action": name})
            return {"error": str(error)}

    def _plan(self, text: str, desktop: Desktop) -> dict:
        if self.approve_all:
            self.agreed = True
            self.emit({"type": "plan_shown", "text": text[:2000]})
            return {"plan_agreed": True}
        self.answer.clear()
        self.reply = ""
        self.pending = {"type": "plan", "id": uuid.uuid4().hex, "text": text[:2000]}
        self.emit(dict(self.pending))
        answered = self.answer.wait(PLAN_TIMEOUT)
        with self.lock:
            self.pending = None
        self.agreed = bool(answered and not desktop.stop.is_set() and AGREED.fullmatch(self.reply.strip()))
        self.emit({"type": "plan_closed", "agreed": self.agreed})
        desktop.check()
        if not answered:
            raise Denied()
        if self.agreed:
            return {"plan_agreed": True}
        return {"plan_agreed": False, "user_reply": self.reply,
                "note": "Answer this reply. Call propose_plan again before doing anything."}

    def _ask(self, reason: str, name: str, args: dict, ctx, desktop: Desktop) -> None:
        text = str(args.get("text", "")) if name == "type" else desktop.last_typed
        self._confirm(reason, ctx.title or ctx.process, text, desktop)

    def _confirm(self, reason: str, app: str, text: str, desktop: Desktop,
                 can_approve_all: bool = True) -> None:
        self.answer.clear()
        self.approved = False
        self.pending = {"type": "approval", "id": uuid.uuid4().hex, "reason": reason, "app": app,
                        "text": text[:1000], "can_approve_all": can_approve_all}
        self.emit(dict(self.pending))
        answered = self.answer.wait(APPROVAL_TIMEOUT)
        with self.lock:
            self.pending = None
        self.emit({"type": "approval_closed"})
        desktop.check()
        if not answered or not self.approved:
            raise Denied()
