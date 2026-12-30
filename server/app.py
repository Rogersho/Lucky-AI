"""Local API. Only this computer can reach it, and every request needs the token in data/token."""
import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import config, history, hotkey, planner, providers, record, report, scheduler, telegram, undo
from .agent import Agent

log = logging.getLogger("lucky_ai.app")


class ProviderIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    kind: str
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)
    needs_key: bool = True


class KeyIn(BaseModel):
    key: str = Field(max_length=1000)


class ActiveIn(BaseModel):
    provider: str


class SettingsIn(BaseModel):
    """Only the settings that are sent are changed."""
    folder: str | None = Field(None, max_length=260)
    task_minutes: int | None = Field(None, ge=0, le=1440)
    task_cost: float | None = Field(None, ge=0, le=100)
    day_cost: float | None = Field(None, ge=0, le=1000)
    mode: Literal["careful", "serious"] | None = None
    speed: Literal["slow", "normal", "fast"] | None = None
    border: bool | None = None
    labels: bool | None = None
    keys: bool | None = None
    countdown: int | None = Field(None, ge=0, le=10)
    key_stop: str | None = Field(None, max_length=40)
    key_pause: str | None = Field(None, max_length=40)
    private_apps: list[str] | None = Field(None, max_length=100)
    brain_provider: str | None = Field(None, max_length=40)
    brain_model: str | None = Field(None, max_length=200)
    cat_size: float | None = Field(None, ge=0.7, le=1.6)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class SavedIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=8000)
    parts: list[dict] | None = None


class LessonIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=8000)
    steps: list[str] = Field(min_length=1, max_length=200)
    parts: list[dict] = Field(default=[], max_length=12)


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=4000)
    kind: Literal["once", "interval", "daily"]
    spec: str = Field(min_length=1, max_length=60)
    away: bool = True


class SchedulePatch(BaseModel):
    enabled: bool | None = None
    name: str | None = Field(None, min_length=1, max_length=80)
    command: str | None = Field(None, min_length=1, max_length=4000)
    kind: Literal["once", "interval", "daily"] | None = None
    spec: str | None = Field(None, min_length=1, max_length=60)


def authorized(headers) -> bool:
    # Browsers always send Origin on WebSockets and cross-site calls. Lucky AI's UI never does.
    if "origin" in headers:
        return False
    return secrets.compare_digest(headers.get("authorization", "").encode(),
                                  f"Bearer {config.token()}".encode())


def require_token(request: Request) -> None:
    if not authorized(request.headers):
        raise HTTPException(401, "Not allowed")


def check_url(url: str) -> None:
    parsed = urlparse(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if not parsed.hostname or not (parsed.scheme == "https" or (parsed.scheme == "http" and local)):
        raise HTTPException(422, "Use an https address, or http for a model on this computer.")


def _number(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def create_app(agent_factory=Agent, on_shutdown=lambda: None, on_keys=lambda: None) -> FastAPI:
    clients: set[asyncio.Queue] = set()
    state = {}

    @asynccontextmanager
    async def lifespan(app):
        loop = asyncio.get_running_loop()

        def emit(event: dict) -> None:
            events = [event]
            if bot := state.get("telegram"):
                bot.event(event)
                events = bot.for_pc(event)

            def deliver():
                for queue in clients:
                    for one in events:
                        queue.put_nowait(one)
            try:
                loop.call_soon_threadsafe(deliver)
            except RuntimeError:
                pass  # the server is closing
        history.interrupted()
        undo.clean()
        agent = agent_factory(emit)
        app.state.agent = state["agent"] = agent
        sched = scheduler.Scheduler(agent)
        agent.scheduler = sched
        sched.start()
        bot = telegram.Bot(agent, on_change=lambda: emit({"type": "telegram"}))
        agent.telegram = state["telegram"] = bot
        bot.start()
        yield
        await asyncio.to_thread(state["agent"].shutdown)
        bot.stop()

    app = FastAPI(title="Lucky AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    guard = [Depends(require_token)]

    def provider_or_404(cfg, provider_id):
        if provider_id not in cfg["providers"]:
            raise HTTPException(404, "Unknown provider")
        return cfg["providers"][provider_id]

    @app.get("/api/config", dependencies=guard)
    def get_config():
        cfg = config.load()
        for provider_id, p in cfg["providers"].items():
            p["has_key"] = bool(config.get_key(provider_id))
        cfg["tasks_folder"] = str(config.tasks_folder())
        return cfg

    @app.put("/api/settings", dependencies=guard)
    def put_settings(body: SettingsIn):
        new = body.model_dump(exclude_none=True)
        if new.get("folder", "").strip() and not Path(new["folder"].strip()).is_absolute():
            raise HTTPException(422, "Use a full folder path, such as D:\\Lucky AI.")
        for name in ("key_stop", "key_pause"):
            if name in new and not hotkey.parse(new[name]):
                raise HTTPException(422, "Use Ctrl, Alt or Shift with one letter or F key, such as ctrl+alt+x.")
        cfg = config.load()
        both = {**cfg["settings"], **new}
        if both["key_stop"] == both["key_pause"]:
            raise HTTPException(422, "Stop and pause need different keys.")
        cfg["settings"] = both
        config.save(cfg)
        if {"key_stop", "key_pause"} & set(new):
            on_keys()
        return both

    @app.put("/api/active", dependencies=guard)
    def set_active(body: ActiveIn):
        cfg = config.load()
        provider_or_404(cfg, body.provider)
        cfg["active"] = body.provider
        config.save(cfg)
        return {"ok": True}

    @app.put("/api/providers/{provider_id}", dependencies=guard)
    def put_provider(provider_id: str, body: ProviderIn):
        if not config.valid_id(provider_id):
            raise HTTPException(422, "Use lowercase letters, numbers and dashes for the provider id.")
        if body.kind not in providers.KINDS:
            raise HTTPException(422, "Unknown provider kind")
        data = body.model_dump()
        if body.kind == "openai":
            check_url(body.base_url)
        else:
            data.pop("base_url")
        cfg = config.load()
        cfg["providers"][provider_id] = data
        config.save(cfg)
        return {"ok": True}

    @app.put("/api/providers/{provider_id}/key", dependencies=guard)
    def put_key(provider_id: str, body: KeyIn):
        provider_or_404(config.load(), provider_id)
        config.set_key(provider_id, body.key.strip())
        return {"ok": True}

    @app.post("/api/providers/{provider_id}/test", dependencies=guard)
    def test_provider(provider_id: str):
        settings = provider_or_404(config.load(), provider_id)
        try:
            providers.check(settings, config.get_key(provider_id))
        except Exception as error:
            log.warning("Provider test failed: %s", type(error).__name__)
            return {"ok": False, "message": providers.explain(error)}
        return {"ok": True, "message": "Connected."}

    @app.get("/api/telegram", dependencies=guard)
    def telegram_status():
        return state["telegram"].status()

    @app.put("/api/telegram", dependencies=guard)
    def telegram_token(body: KeyIn):
        if problem := state["telegram"].use(body.key.strip()):
            raise HTTPException(422, problem)
        return state["telegram"].status()

    @app.delete("/api/telegram", dependencies=guard)
    def telegram_off(token: bool = False):
        """Unlinks the phone; with ?token=true the bot is removed too."""
        state["telegram"].forget(token)
        return state["telegram"].status()

    @app.get("/api/history", dependencies=guard)
    def get_history():
        return history.load()

    @app.delete("/api/history", dependencies=guard)
    def clear_history():
        history.clear()
        return []

    @app.get("/api/tasks/{task}", dependencies=guard)
    def get_task(task: int):
        item = history.get(task)
        if not item:
            raise HTTPException(404, "This task is no longer in the list.")
        return item

    @app.delete("/api/tasks/{task}", dependencies=guard)
    def delete_task(task: int):
        if task in state["agent"].jobs:
            raise HTTPException(409, "Stop the task first.")
        history.delete(task)
        return {"ok": True}

    @app.post("/api/tasks/{task}/resume", dependencies=guard)
    def resume(task: int):
        if not state["agent"].resume(task):
            raise HTTPException(409, "This task cannot be continued.")
        return {"ok": True}

    @app.post("/api/tasks/{task}/later", dependencies=guard)
    def later(task: int):
        """Not now: it stays in the list, but Lucky AI does not offer it again at the next start."""
        if task not in state["agent"].jobs and history.get(task):
            history.update(task, outcome="stopped")
        return {"ok": True}

    @app.post("/api/tasks/{task}/undo", dependencies=guard)
    def undo_task(task: int):
        if task in state["agent"].jobs:
            raise HTTPException(409, "Stop the task first.")
        done, failed = undo.undo(task)
        text = f"Undone: {', '.join(done)}." if done else "There was nothing to undo."
        if failed:
            text += f" Could not undo: {', '.join(failed)}."
        return {"ok": not failed, "message": text}

    @app.post("/api/tasks/{task}/save", dependencies=guard)
    def save_task(task: int, body: NameIn):
        item = history.get(task)
        if not item or item["outcome"] != "done" or not item["plan"].get("parts"):
            raise HTTPException(409, "Only a finished task can be saved.")
        history.save_task(body.name, item["command"], item["plan"])
        return {"ok": True}

    @app.get("/api/unfinished", dependencies=guard)
    def unfinished():
        return history.unfinished()

    @app.get("/api/lists/{name}", dependencies=guard)
    def get_list(name: str):
        if name not in history.LISTS:
            raise HTTPException(404, "Unknown list")
        return history.rows(name)

    @app.delete("/api/lists/{name}/{row}", dependencies=guard)
    def delete_row(name: str, row: int):
        if name not in history.LISTS:
            raise HTTPException(404, "Unknown list")
        history.remove(name, row)
        return {"ok": True}

    @app.post("/api/facts", dependencies=guard)
    def add_fact(body: TextIn):
        history.remember(body.text)
        return {"ok": True}

    @app.put("/api/facts/{row}", dependencies=guard)
    def change_fact(row: int, body: TextIn):
        history.remember(body.text, replaces=row)
        return {"ok": True}

    @app.put("/api/saved/{row}", dependencies=guard)
    def change_saved(row: int, body: SavedIn):
        item = next((s for s in history.rows("saved") if s["id"] == row), None)
        if not item:
            raise HTTPException(404, "Unknown saved task")
        history.remove("saved", row)
        history.save_task(body.name, body.command, item["plan"] if body.command == item["command"] else
                          {**item["plan"], "parts": [{"title": p["title"], "done_when": p["done_when"]}
                                                     for p in body.parts or item["plan"]["parts"]]})
        return {"ok": True}

    @app.post("/api/record/start", dependencies=guard)
    def start_recording():
        try:
            if not state["agent"].record():
                raise HTTPException(409, "Wait until the running task is finished, then press Record.")
        except OSError as error:
            raise HTTPException(409, str(error)) from error
        return {"ok": True}

    @app.post("/api/record/stop", dependencies=guard)
    def stop_recording(keep: bool = True):
        steps = state["agent"].stop_recording()
        if not keep or not steps:
            return {"steps": []}
        try:
            return state["agent"].draft(steps)
        except Exception as error:  # without the AI the user can still save the steps as they are
            log.warning("The lesson was not cleaned up: %s", type(error).__name__)
            return record.draft(lambda *_: "", steps)

    @app.post("/api/record/save", dependencies=guard)
    def save_lesson(body: LessonIn):
        parts = [{"title": str(p.get("title", ""))[:200], "done_when": str(p.get("done_when", ""))[:300]}
                 for p in body.parts if str(p.get("title", "")).strip()]
        steps = [s.strip()[:1200] for s in body.steps if s.strip()]
        blank = " ".join(dict.fromkeys(f"[{b}]" for b in planner.blanks("\n".join(steps))
                                       if f"[{b}]" not in body.command))
        history.save_task(body.name, f"{body.command} {blank}".strip(), {
            "kind": "large", "screen": True, "shown": steps,
            "parts": parts or [{"title": body.name, "done_when": "Every step was done and worked"}]})
        return {"ok": True}

    @app.get("/api/report", dependencies=guard)
    def get_report(day: str = ""):
        return report.daily(day)

    @app.get("/api/schedules", dependencies=guard)
    def list_schedules():
        return history.schedules()

    @app.post("/api/schedules", dependencies=guard)
    def add_schedule(body: ScheduleIn):
        try:
            return scheduler.create_schedule(body.name, body.command, body.kind, body.spec, body.away)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.put("/api/schedules/{row}", dependencies=guard)
    def update_schedule(row: int, body: SchedulePatch):
        existing = history.get_schedule(row)
        if not existing:
            raise HTTPException(404, "Unknown schedule")
        changes = body.model_dump(exclude_none=True)
        kind = changes.get("kind", existing["kind"])
        spec = changes.get("spec", existing["spec"])
        if "kind" in changes or "spec" in changes or (changes.get("enabled") and not existing["next_run"]):
            try:
                changes["next_run"] = scheduler.compute_next(kind, spec)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
        history.update_schedule(row, **changes)
        return history.get_schedule(row)

    @app.post("/api/schedules/{row}/run", dependencies=guard)
    def run_schedule_now(row: int):
        existing = history.get_schedule(row)
        if not existing:
            raise HTTPException(404, "Unknown schedule")
        job = state["agent"].start_unattended(existing["command"], title=existing["name"], schedule_id=row)
        return {"ok": True, "task": job.id}

    @app.delete("/api/schedules/{row}", dependencies=guard)
    def delete_schedule(row: int):
        history.delete_schedule(row)
        return {"ok": True}

    @app.post("/api/shutdown", dependencies=guard)
    def shutdown():
        state["agent"].stop()
        on_shutdown()
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        if not authorized(socket.headers):
            await socket.close(1008)
            return
        await socket.accept()
        agent, queue = state["agent"], asyncio.Queue()
        clients.add(queue)
        await socket.send_json(agent.snapshot())

        async def forward():
            while True:
                await socket.send_json(await queue.get())
        sender = asyncio.create_task(forward())
        try:
            while True:
                message = await socket.receive_json()
                kind = message.get("type") if isinstance(message, dict) else None
                if kind == "hello":
                    agent.overlay_hwnd = int(message.get("hwnd") or 0)
                elif kind == "run" and str(message.get("text", "")).strip():
                    agent.say(str(message["text"]).strip()[:8000], _number(message.get("task")))
                elif kind == "stop":
                    agent.stop(_number(message.get("task")))
                elif kind == "pause":
                    agent.pause(message.get("on") is not False, _number(message.get("task")))
                elif kind == "approve_all":
                    agent.set_approve_all(message.get("on") is True)
                elif kind == "agree":
                    agent.agree(str(message.get("id")))
                elif kind == "answer":
                    agent.answer(str(message.get("id")), text=str(message.get("text", ""))[:8000])
                elif kind == "approve":
                    agent.approve(str(message.get("id")), message.get("ok") is True, message.get("always") is True,
                                  message.get("trust") is True)
                elif kind == "resume":
                    if not agent.resume(_number(message.get("task"))):
                        queue.put_nowait({"type": "notice", "text": "This task cannot be continued."})
                elif kind == "run_saved":
                    saved = next((s for s in history.rows("saved") if s["id"] == message.get("id")), None)
                    answers = message.get("answers") if isinstance(message.get("answers"), dict) else {}
                    if saved:
                        agent.run_saved(saved, {str(k): str(v)[:500] for k, v in answers.items()})
                elif kind == "order" and isinstance(message.get("ids"), list):
                    agent.reorder([_number(i) for i in message["ids"]])
                elif kind == "new":
                    agent.new_conversation()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            sender.cancel()
            clients.discard(queue)
            if not clients:
                if agent.recorder:
                    agent.stop_recording()
                agent.stop(interactive_only=True)  # stop interactive screen work; unattended/scheduled jobs keep running safely

    return app
