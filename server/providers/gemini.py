"""Google Gemini, using its built-in desktop computer-use tool."""
import base64
import json

from .base import SYSTEM_PROMPT, Blocked, Call, ProviderError, Result, Turn, function_tools


def _client(key: str):
    from google import genai  # slow to import, so only when it is needed
    return genai.Client(api_key=key)


# Gemini's own confirmations that "approve all" switches off. Payments, accounts, consent, legal terms and
# sensitive records are left on, and whenever Gemini still asks for confirmation the user is really asked.
APPROVE_ALL_POLICIES = ["communication_tool", "data_modification"]


def _tools(scan: bool, approve_all: bool, screen: bool = True) -> list[dict]:
    functions = [{"type": "function", **t} for t in function_tools(screen)]
    if not screen:
        return functions
    control = {"type": "computer_use", "environment": "desktop", "enable_prompt_injection_detection": scan}
    if approve_all:
        control["disabled_safety_policies"] = APPROVE_ALL_POLICIES
    return [control, *functions]


def _tokens(result) -> tuple[int, int]:
    usage = getattr(result, "usage", None)
    count = lambda name: getattr(usage, name, None) or 0
    return count("total_input_tokens"), count("total_output_tokens") + count("total_thought_tokens")


def _image(png: bytes) -> dict:
    # Gemini computer use rejects every image type except PNG.
    return {"type": "image", "data": base64.b64encode(png).decode(), "mime_type": "image/png"}


class GeminiSession:
    def __init__(self, settings: dict, key: str, client=None, screen: bool = True):
        self.client = client or _client(key)
        self.screen = screen
        self.model = settings["model"]
        self.ids: list[str] = []
        self.closed = False
        self.approve_all = False  # set by the agent when the user chose it
        self.last: list[dict] = []

    def _create(self, content: list[dict], scan: bool = True) -> Turn:
        self.last = content
        tools = _tools(scan, self.approve_all, self.screen)
        extra = {"previous_interaction_id": self.ids[-1]} if self.ids else {}
        for attempt in (1, 2):
            try:
                result = self.client.interactions.create(
                    model=self.model, input=content, tools=tools, system_instruction=SYSTEM_PROMPT,
                    timeout=45, **extra)
                break
            except Exception as error:
                if getattr(error, "status_code", None) == 400 and "safety violation" in str(error).lower():
                    raise Blocked("Gemini's safety check refused this request, so I stopped there. Try with "
                                  "another window in front, reword it, or choose another model.") from error
                # Asking again is safe: nothing happens on the computer until an answer arrives.
                busy = "Timeout" in type(error).__name__ or getattr(error, "status_code", None) == 503
                if attempt == 2 or not busy or self.closed:
                    raise
        if self.closed:  # the user pressed Stop while this answer was on its way
            self.client.interactions.delete(result.id, timeout=15)
            raise ProviderError("The conversation was closed.")
        self.ids.append(result.id)
        text, calls = [], []
        for step in result.steps or []:
            if step.type == "function_call":
                calls.append(Call(step.id, step.name, dict(step.arguments or {})))
            elif step.type == "model_output":
                text += [c.text for c in step.content or [] if c.type == "text"]
        if not calls and not text:
            raise ProviderError(f"Gemini stopped without an answer (status: {getattr(result, 'status', 'unknown')}).")
        return Turn(" ".join(text).strip(), calls, _tokens(result))

    def send(self, text: str, png: bytes | None) -> Turn:
        return self._create([{"type": "text", "text": text}, *([_image(png)] if png else [])])

    def reply(self, results: list[Result], png: bytes | None) -> Turn:
        image = [_image(png)] if png else []
        return self._create([{
            "type": "function_result", "name": r.call.name, "call_id": r.call.id,
            "result": [{"type": "text", "text": json.dumps(r.data, ensure_ascii=False)}, *image],
        } for r in results])

    def retry_blocked(self) -> Turn:
        """Send the refused request once more without the screenshot scan. Later requests use it again."""
        return self._create(self.last, scan=False)

    def close(self) -> None:
        """Delete the stored conversation, including its screenshots, from Google's servers."""
        self.closed, failed = True, 0
        for interaction_id in self.ids:
            try:
                self.client.interactions.delete(interaction_id, timeout=15)
            except Exception:
                failed += 1
        self.ids.clear()
        if failed:
            raise ProviderError(f"{failed} stored Gemini steps could not be deleted. "
                                "You can delete them in the AI Studio logs.")


def check(settings: dict, key: str) -> None:
    client = _client(key)  # keep a reference: the SDK closes the connection when it is dropped
    client.models.get(model=settings["model"])


def think(settings: dict, key: str, system: str, text: str, images: list[bytes]) -> Turn:
    """One question without tools. Nothing is stored at Google."""
    client = _client(key)
    result = client.interactions.create(
        model=settings["model"], system_instruction=system, store=False, timeout=60,
        input=[{"type": "text", "text": text}, *(_image(png) for png in images)])
    answer = " ".join(c.text for step in result.steps or [] if step.type == "model_output"
                      for c in step.content or [] if c.type == "text")
    return Turn(answer.strip(), [], _tokens(result))
