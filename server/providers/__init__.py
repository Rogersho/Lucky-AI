"""Provider registry. To add a new kind, write a module like gemini.py and list it here."""
from . import gemini, openai_compat
from .base import Blocked, Call, ProviderError, Result, Session, Turn

KINDS = {
    "gemini": (gemini.GeminiSession, gemini.check, gemini.think),
    "openai": (openai_compat.OpenAICompatSession, openai_compat.check, openai_compat.think),
}


def validate(settings: dict, key: str) -> None:
    label = settings.get("label", "This provider")
    if not settings.get("model"):
        raise ProviderError(f"Choose a model for {label} in Settings.")
    if not key and settings.get("needs_key", True):
        raise ProviderError(f"Add your {label} API key in Settings.")


def create_session(settings: dict, key: str, screen: bool = True) -> Session:
    validate(settings, key)
    return KINDS[settings["kind"]][0](settings, key, screen=screen)


def think(settings: dict, key: str, system: str, text: str, images: list[bytes]) -> Turn:
    """One question to an AI, with no tools: used to plan, to check and to read."""
    validate(settings, key)
    return KINDS[settings["kind"]][2](settings, key, system, text, images)


def check(settings: dict, key: str) -> None:
    validate(settings, key)
    KINDS[settings["kind"]][1](settings, key)


def _detail(error: Exception) -> str:
    """The provider's own one-line explanation, wherever its SDK put it."""
    body = getattr(error, "body", None) or getattr(error, "details", None)
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        body = body.get("error", body)
        if isinstance(body, dict) and isinstance(body.get("message"), str):
            return body["message"].strip()[:240]
    return ""


def explain(error: Exception) -> str:
    """Turn a provider or network failure into a message for the floating bar."""
    if isinstance(error, ProviderError):
        return str(error)
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    detail = _detail(error)
    if status in (401, 403) or "API key not valid" in detail or "API_KEY_INVALID" in str(error):
        return "The AI provider rejected the API key. Check it in Settings."
    if status == 404:
        return "The AI provider does not know that model. Check the model name in Settings."
    if status == 429 and "limit: 0" in detail:
        return "Your AI plan does not include that model. Choose another model in Settings or upgrade the plan."
    if status == 429:
        return "The AI provider's usage limit was reached. Wait a moment or check your plan."
    if status == 503:
        return "The AI provider is overloaded right now. Try again shortly, or choose another model in Settings."
    if "Timeout" in type(error).__name__:
        return "The AI provider took too long to answer. Try again, or choose another model in Settings."
    if isinstance(status, int) and status >= 500:
        return "The AI provider is having problems. Try again shortly."
    if type(error).__name__ in ("APIConnectionError", "ConnectError"):
        return "Could not reach the AI provider. Check your internet connection and the address in Settings."
    return f"The AI request failed: {detail or type(error).__name__}"


__all__ = ["Blocked", "Call", "ProviderError", "Result", "Session", "Turn", "check", "create_session", "explain", "think"]
