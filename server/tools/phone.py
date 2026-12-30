"""Sends a file to the user's own phone."""
from . import ToolError, tool
from .files import readable, secret_risk


@tool("send_to_phone", "Send a file from this computer to the user's own Telegram chat with Lucky AI. Use it when the user asks for a "
                       "file here or on their phone. It cannot send to anyone else. Plain answers reach the user anyway.",
      {"path": {"type": "string"}}, risk=lambda job, a: secret_risk([a["path"]], "Telegram"))
def send_to_phone(job, a):
    from ..telegram import BIGGEST_OUT
    path, bot = readable(a["path"]), getattr(job.agent, "telegram", None)
    if not bot or not bot.linked():
        raise ToolError("Telegram is not linked. The user can do that in Settings.")
    if not path.is_file():
        raise ToolError("Only a file can be sent. Zip the folder first.")
    if path.stat().st_size > BIGGEST_OUT:
        raise ToolError("The file is over 50 MB, which is more than Telegram allows.")
    if not path.stat().st_size:
        raise ToolError("The file is empty.")
    bot.send_file(path)
    return {"sending": path.name}
