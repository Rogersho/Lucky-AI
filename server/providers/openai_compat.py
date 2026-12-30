"""Any service with an OpenAI-style chat API: OpenAI, OpenRouter, Ollama, LM Studio and others."""
import base64
import json

from .base import SYSTEM_PROMPT, Call, ProviderError, Result, Turn, function_tools, tool

_N = {"type": "integer", "minimum": 0, "maximum": 999}
_XY = {"x": _N, "y": _N}
_KEY = {"key": {"type": "string"}}
KEEP_IMAGES = 3

ACTIONS = [
    tool("click", "Left click.", _XY),
    tool("double_click", "Double click.", _XY),
    tool("triple_click", "Triple click, for example to select a line.", _XY),
    tool("right_click", "Right click.", _XY),
    tool("move", "Move the mouse without clicking.", _XY),
    tool("drag_and_drop", "Drag from one point to another.",
         {"start_x": _N, "start_y": _N, "end_x": _N, "end_y": _N}),
    tool("scroll", "Scroll at a point.",
         {**_XY, "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
          "magnitude_in_pixels": {"type": "integer"}}, ["x", "y", "direction"]),
    tool("type", "Type text into the focused field.",
         {"text": {"type": "string"}, "press_enter": {"type": "boolean"}}, ["text"]),
    tool("press_key", "Press one key, such as enter, tab, esc or down.", _KEY),
    tool("hotkey", "Press keys together, such as ctrl and a.",
         {"keys": {"type": "array", "items": {"type": "string"}}}),
    tool("wait", "Wait for the screen to finish loading.", {"seconds": {"type": "integer"}}),
    tool("take_screenshot", "Look at the screen again."),
]


def _tools(screen: bool) -> list[dict]:
    return [{"type": "function", "function": t} for t in [*(ACTIONS if screen else []), *function_tools(screen)]]


def _tokens(response) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    return getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0


def _client(settings: dict, key: str):
    from openai import OpenAI  # slow to import, so only when it is needed
    return OpenAI(api_key=key or "not-needed", base_url=settings["base_url"], timeout=90)


class OpenAICompatSession:
    def __init__(self, settings: dict, key: str, client=None, screen: bool = True):
        self.client = client or _client(settings, key)
        self.screen = screen
        self.model = settings["model"]
        self.messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

    def _add_screen(self, text: str, png: bytes | None) -> None:
        if not png:
            self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
            return
        url = "data:image/png;base64," + base64.b64encode(png).decode()
        self.messages.append({"role": "user", "content": [
            {"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": url}}]})
        with_images = [m for m in self.messages if m["role"] == "user" and len(m["content"]) > 1]
        for message in with_images[:-KEEP_IMAGES]:
            message["content"] = message["content"][:1]  # old screenshots only add cost

    def _create(self) -> Turn:
        response = self.client.chat.completions.create(model=self.model, messages=self.messages, tools=_tools(self.screen))
        if not response.choices:
            raise ProviderError("The AI service returned an empty answer.")
        message = response.choices[0].message
        raw_msg = message.model_dump(exclude_none=True)
        # Strip provider-specific extras (e.g. reasoning/refusal) that some OpenAI-compat APIs reject on replay.
        clean_msg = {k: raw_msg[k] for k in ("role", "content", "tool_calls") if k in raw_msg}
        self.messages.append(clean_msg)
        calls = []
        for c in message.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            if not isinstance(args, dict):
                raise ProviderError("The model sent an action Lucky AI could not read. Try a stronger model.")
            calls.append(Call(c.id, c.function.name, args))
        if not calls and not message.content:
            raise ProviderError("The model stopped without an answer.")
        return Turn((message.content or "").strip(), calls, _tokens(response))

    def send(self, text: str, png: bytes | None) -> Turn:
        self._add_screen(text, png)
        return self._create()

    def reply(self, results: list[Result], png: bytes | None) -> Turn:
        for r in results:
            self.messages.append({"role": "tool", "tool_call_id": r.call.id,
                                  "content": json.dumps(r.data, ensure_ascii=False)})
        if png:
            self._add_screen("Current screen.", png)
        return self._create()

    def close(self) -> None:
        self.messages = self.messages[:1]


def check(settings: dict, key: str) -> None:
    client = _client(settings, key)
    client.models.list()


def think(settings: dict, key: str, system: str, text: str, images: list[bytes]) -> Turn:
    content = [{"type": "text", "text": text}]
    for png in images:
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/png;base64," + base64.b64encode(png).decode()}})
    client = _client(settings, key)
    try:
        response = client.chat.completions.create(
            model=settings["model"], messages=[{"role": "system", "content": system}, {"role": "user", "content": content}])
    finally:
        if hasattr(client, "close"):
            client.close()
    if not response.choices:
        raise ProviderError("The AI service returned an empty answer.")
    return Turn((response.choices[0].message.content or "").strip(), [], _tokens(response))
