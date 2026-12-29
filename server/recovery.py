"""Decides what to do when something goes wrong: wait, try another way, or ask the user."""
import json

WAITS = (3, 8, 20, 45, 60, 60)
ASK_AFTER = 3
OFTEN = {"scroll", "wait", "take_screenshot", "press_key"}  # normal to repeat


def is_temporary(error: Exception) -> bool:
    """A busy AI or a lost connection, where asking again is safe: no action happens until an answer arrives."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    text = str(error)
    if status == 429:  # a short limit passes by itself, a daily one or a plan without the model does not
        return not any(word in text for word in ("limit: 0", "PerDay", "per day", "quota_exceeded_day"))
    if isinstance(status, int):
        return status >= 500 or status == 408
    name = type(error).__name__
    return "Timeout" in name or name in ("APIConnectionError", "ConnectError", "ReadError", "RemoteProtocolError",
                                         "NetworkError", "ConnectionError")


class Progress:
    """Notices when the work goes in circles."""

    def __init__(self):
        self.last = ""
        self.repeats = 0
        self.warnings = 0

    @staticmethod
    def _key(name: str, args: dict) -> str:
        args = {k: v for k, v in args.items() if k not in ("intent", "safety_decision")}
        for axis in ("x", "y"):  # nearly the same spot is the same click
            if isinstance(args.get(axis), (int, float)):
                args[axis] = round(args[axis] / 15)
        return json.dumps([name, args], sort_keys=True, default=str)

    def note(self, name: str, args: dict) -> str:
        """'' to go on, 'change' to try another way, 'ask' when the user has to help."""
        limit = 10 if name in OFTEN else ASK_AFTER
        key = self._key(name, args)
        self.repeats = self.repeats + 1 if key == self.last else 1
        self.last = key
        if self.repeats < limit:
            return ""
        self.repeats = 0
        self.warnings += 1
        return "ask" if self.warnings >= ASK_AFTER else "change"


ANOTHER_WAY = ("You did the same step several times and nothing changed. Do not repeat it. Try another way: "
               "click_control with the name, the keyboard, a menu, or a direct tool.")
