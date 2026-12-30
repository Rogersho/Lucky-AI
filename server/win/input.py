"""Mouse and keyboard input through the Windows SendInput API."""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.VkKeyScanW.argtypes = (ctypes.c_wchar,)
user32.VkKeyScanW.restype = ctypes.c_short
ULONG_PTR = ctypes.c_size_t


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ULONG_PTR)]


class _Key(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ULONG_PTR)]


class _Union(ctypes.Union):
    _fields_ = [("mi", _Mouse), ("ki", _Key)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


KEYUP, UNICODE, EXTENDED = 0x2, 0x4, 0x1
BUTTONS = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}
WHEEL, HWHEEL = 0x800, 0x1000

VK = {
    "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "capslock": 0x14,
    "printscreen": 0x2C, "menu": 0x5D,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
ALIASES = {
    "return": "enter", "escape": "esc", "control": "ctrl", "controlleft": "ctrl", "controlright": "ctrl",
    "meta": "win", "super": "win", "windows": "win", "cmd": "win", "command": "win", "option": "alt",
    "del": "delete", "ins": "insert", "pgup": "pageup", "pgdn": "pagedown", "page_up": "pageup",
    "page_down": "pagedown", "arrowleft": "left", "arrowright": "right", "arrowup": "up",
    "arrowdown": "down", " ": "space", "spacebar": "space", "contextmenu": "menu", "apps": "menu",
}
EXTENDED_KEYS = {"delete", "insert", "home", "end", "pageup", "pagedown",
                 "left", "up", "right", "down", "win", "menu"}


def normalize_key(name: str) -> str:
    key = name if name == " " else name.strip().lower()
    return ALIASES.get(key, key)


def split_combo(value: str) -> list[str]:
    """'Ctrl+A' -> ['ctrl', 'a'], while a lone '+' stays a key."""
    if len(value) > 1 and "+" in value:
        return [normalize_key(p) for p in value.split("+") if p]
    return [normalize_key(value)]


def _vk(key: str) -> int:
    if key in VK:
        return VK[key]
    if len(key) == 1:
        code = user32.VkKeyScanW(ctypes.c_wchar(key))
        if code != -1:
            return code & 0xFF
    raise ValueError(f"Unknown key: {key}")


def _send(*items: _Input) -> None:
    array = (_Input * len(items))(*items)
    if user32.SendInput(len(items), array, ctypes.sizeof(_Input)) != len(items):
        raise OSError("Windows blocked the input. The app may be running as administrator.")


def _key_input(vk=0, scan=0, flags=0) -> _Input:
    return _Input(1, _Union(ki=_Key(vk, scan, flags, 0, 0)))


def _mouse_input(flags, data=0) -> _Input:
    return _Input(0, _Union(mi=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))


def key_down(key: str) -> None:
    _send(_key_input(vk=_vk(key), flags=EXTENDED if key in EXTENDED_KEYS else 0))


def key_up(key: str) -> None:
    _send(_key_input(vk=_vk(key), flags=KEYUP | (EXTENDED if key in EXTENDED_KEYS else 0)))


def press(keys: list[str]) -> None:
    for key in keys:
        _vk(key)  # reject unknown keys before anything is held down
    held = []
    try:
        for key in keys:
            key_down(key)
            held.append(key)
            time.sleep(0.02)
    finally:
        for key in reversed(held):
            key_up(key)


def type_char(char: str) -> None:
    data = char.encode("utf-16-le")
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i + 2], "little")
        _send(_key_input(scan=unit, flags=UNICODE), _key_input(scan=unit, flags=UNICODE | KEYUP))


def move(x: int, y: int, glide: float = 0.45, check=None) -> None:
    """Glide to the point so the user can follow what is happening."""
    pos = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pos))
    steps = max(1, round(glide / 0.012))
    for i in range(1, steps + 1):
        if check:
            check()
        t = i / steps
        t = t * t * (3 - 2 * t)
        user32.SetCursorPos(round(pos.x + (x - pos.x) * t), round(pos.y + (y - pos.y) * t))
        time.sleep(glide / steps)


def button_down(button="left") -> None:
    _send(_mouse_input(BUTTONS[button][0]))


def button_up(button="left") -> None:
    _send(_mouse_input(BUTTONS[button][1]))


def click(button="left", count=1) -> None:
    for i in range(count):
        button_down(button)
        time.sleep(0.02)
        button_up(button)
        if i + 1 < count:
            time.sleep(0.05)


def scroll(direction: str, pixels: int) -> None:
    amount = max(1, round(pixels / 100)) * 120
    if direction in ("down", "left"):
        amount = -amount
    _send(_mouse_input(WHEEL if direction in ("up", "down") else HWHEEL, amount))
