"""Local API. Only this computer can reach it, and every request needs the token in data/token."""
import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import config, history, providers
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


def create_app(agent_factory=Agent, on_shutdown=lambda: None) -> FastAPI:
    clients: set[asyncio.Queue] = set()
    state = {}

    @asynccontextmanager
    async def lifespan(app):
        loop = asyncio.get_running_loop()

        def emit(event: dict) -> None:
            history.record(event)

            def deliver():
                for queue in clients:
                    queue.put_nowait(event)
            try:
                loop.call_soon_threadsafe(deliver)
            except RuntimeError:
                pass  # the server is closing
        app.state.agent = state["agent"] = agent_factory(emit)
        yield
        await asyncio.to_thread(state["agent"].shutdown)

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
        return cfg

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

    @app.get("/api/history", dependencies=guard)
    def get_history():
        return history.load()

    @app.delete("/api/history", dependencies=guard)
    def clear_history():
        history.clear()
        return []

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
                    try:
                        agent.say(str(message["text"]).strip()[:8000])
                    except RuntimeError as error:
                        queue.put_nowait({"type": "notice", "text": str(error)})
                elif kind == "stop":
                    agent.stop()
                elif kind == "approve_all":
                    agent.set_approve_all(message.get("on") is True)
                elif kind == "agree":
                    agent.agree(str(message.get("id")))
                elif kind == "approve":
                    agent.approve(str(message.get("id")), message.get("ok") is True)
                elif kind == "new":
                    agent.new_conversation()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            sender.cancel()
            clients.discard(queue)
            if not clients:
                agent.stop()  # never act on the computer with nobody watching

    return app
