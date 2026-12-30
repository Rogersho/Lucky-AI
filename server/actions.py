"""Runs one model action on the real desktop."""
import re
import time

from . import private, safety
from .win import apps, input as inp, screen, uia, windows

LETTER = 0.02  # seconds between letters; Notepad lost some at 0.008
KEY_ACTIONS = {"press_key", "hotkey", "key_down", "key_up"}
PASSWORD = re.compile(r"pass(word|code|phrase|wort)|mot de passe|contraseña|ijambo.?banga|\bpin\b", re.I)
INTO_PASSWORD = re.compile(rf"({PASSWORD.pattern})\W+(\w+\W+)?(field|box)", re.I)


class Stopped(Exception):
    pass


class ActionError(Exception):
    """A problem the model can read and work around."""


def keys_of(name: str, args: dict) -> list[str]:
    if name not in KEY_ACTIONS:
        return []
    raw = args.get("keys") if name == "hotkey" else [args.get("key", "")]
    if isinstance(raw, str):
        raw = [raw]
    return [k for part in raw or [] for k in inp.split_combo(str(part))]


class Resumed(ActionError):
    """The user paused in the middle of a step and continued later."""


SPEED = {"slow": (1.0, 0.9), "normal": (0.8, 0.6), "fast": (0.12, 0.12)}  # glide, time to read the label
KEY_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "enter": "Enter", "esc": "Esc",
             "pageup": "Page Up", "pagedown": "Page Down", "up": "↑", "down": "↓", "left": "←", "right": "→"}


class Desktop:
    """The mouse, keyboard and windows. `check` raises when the user stopped or paused."""

    def __init__(self, check, wait, overlay_hwnd=lambda: 0, cue=lambda **_: None, speed="normal"):
        self.check, self.pause = check, wait
        self.overlay = overlay_hwnd
        self.cue = cue            # shows the user what is about to happen
        self.glide, self.show = SPEED.get(speed, SPEED["normal"])
        self.held: list[str] = []
        self.button_held = False
        self.last_typed = ""

    def _point(self, args: dict, shot, px="x", py="y") -> tuple[int, int]:
        if args.get(px) is None or args.get(py) is None:
            raise ActionError(f"{px} and {py} are required.")
        x, y = shot.to_pixels(args[px], args[py])
        screen.move_aside(self.overlay(), x, y)
        return x, y

    def context(self, name: str, args: dict, shot) -> safety.Context:
        window = screen.foreground()
        target = uia.Element()
        if name in safety.CLICKS:
            target = uia.element_at(*self._point(args, shot))
        elif name == "click_control":
            target = uia.find(window.hwnd, str(args.get("name", ""))) or target
        focus = uia.focused()
        return safety.Context(window.process, window.title, target, focus, frozenset(self.held))

    def perform(self, name: str, args: dict, shot, ctx: safety.Context) -> dict:
        self.check()
        if ctx.process and private.is_private(ctx.title, ctx.process):
            raise ActionError("The window in front is private. The user does not allow you to use it.")
        handler = getattr(self, f"_do_{name}", None)
        if not handler:
            raise ActionError(f"Unknown action: {name}")
        if name == "type" or name in KEY_ACTIONS:
            if self.overlay() and screen.foreground().hwnd == self.overlay():
                raise ActionError("No app has the keyboard. Click the target field first.")
        return handler(args, shot, ctx) or {}

    def release(self) -> None:
        """Never leave a key or mouse button stuck down."""
        for key in reversed(self.held):
            try:
                inp.key_up(key)
            except (OSError, ValueError):
                pass
        self.held.clear()
        if self.button_held:
            self.button_held = False
            inp.button_up()

    # Mouse
    def _click_at(self, x, y, target=None, intent="", button="left", count=1):
        verb = "Right-click" if button == "right" else "Double-click" if count == 2 else "Click"
        label = (target.name if target and target.name and len(target.name) <= 40 else intent)[:60]
        rect = list(target.rect) if target and target.rect and target.name else [x - 22, y - 22, x + 22, y + 22]
        if rect[2] - rect[0] > 700 or rect[3] - rect[1] > 300:  # a whole page is no useful outline
            rect = [x - 22, y - 22, x + 22, y + 22]
        self.cue(kind="click", rect=rect, label=f"{verb}: {label}" if label else verb)
        inp.move(x, y, self.glide, self.check)
        self.pause(self.show)
        inp.click(button, count)
        self.cue(kind="pulse", x=x, y=y)

    def _click(self, args, shot, ctx, button="left", count=1):
        self._click_at(*self._point(args, shot), ctx.target, str(args.get("intent", "")), button, count)

    def _do_click(self, a, s, c): self._click(a, s, c)
    def _do_double_click(self, a, s, c): self._click(a, s, c, count=2)
    def _do_triple_click(self, a, s, c): self._click(a, s, c, count=3)
    def _do_right_click(self, a, s, c): self._click(a, s, c, "right")
    def _do_middle_click(self, a, s, c): self._click(a, s, c, "middle")
    def _do_move(self, a, s, c): inp.move(*self._point(a, s), self.glide, self.check)

    def _do_click_control(self, a, s, c):
        target = c.target
        if not target.rect:
            raise ActionError(f"No visible control is called {a.get('name')!r}. Use list_controls or the picture.")
        x, y = (target.rect[0] + target.rect[2]) // 2, (target.rect[1] + target.rect[3]) // 2
        screen.move_aside(self.overlay(), x, y)
        self._click_at(x, y, target, str(a.get("intent", "")), count=2 if a.get("double") else 1)
        return {"clicked": target.name[:80], "type": target.kind.removesuffix("Control")}

    def _do_mouse_down(self, a, s, c):
        inp.move(*self._point(a, s), self.glide, self.check)
        self.check()
        self.button_held = True
        inp.button_down()

    def _do_mouse_up(self, a, s, c):
        inp.move(*self._point(a, s))
        inp.button_up()
        self.button_held = False

    def _do_drag_and_drop(self, a, s, c):
        start, end = self._point(a, s, "start_x", "start_y"), self._point(a, s, "end_x", "end_y")
        inp.move(*start, self.glide, self.check)
        self.check()
        self.button_held = True
        inp.button_down()
        try:
            self.pause(0.15)
            inp.move(*end, glide=0.8, check=self.check)
            self.pause(0.15)
        finally:
            inp.button_up()
            self.button_held = False

    def _do_scroll(self, a, s, c):
        direction = str(a.get("direction", "down")).lower()
        if direction not in ("up", "down", "left", "right"):
            raise ActionError("direction must be up, down, left or right.")
        inp.move(*self._point(a, s), self.glide, self.check)
        self.check()
        inp.scroll(direction, int(a.get("magnitude_in_pixels") or 300))

    # Keyboard
    @staticmethod
    def _for_password(intent: str) -> bool:
        """The click may have missed, and then a password would land in a field where everyone can read it."""
        return bool(PASSWORD.search(intent)) and (
            bool(INTO_PASSWORD.search(intent)) or uia.has_password(screen.foreground().hwnd))

    def _do_type(self, a, s, c):
        if c.focus.password or self._for_password(str(a.get("intent", ""))):
            raise ActionError("Passwords are only typed by the user. Ask the user to fill it in themselves.")
        text = str(a.get("text", "")).replace("\r\n", "\n")
        window = screen.foreground().hwnd
        self.last_typed = text
        self.cue(kind="typing", text=text[:120])
        for n, char in enumerate(text):
            try:
                self.check()
            except Resumed:
                raise Resumed(f"The user paused while you typed. {n} of {len(text)} characters are in the field. "
                              "Look at it before you go on.") from None
            if screen.foreground().hwnd != window:
                raise ActionError("Another window took focus, so typing stopped partway. Check the screen.")
            if char == "\n":
                # A plain Enter would send a half-written message in chat apps.
                inp.press(["shift", "enter"] if safety.is_messaging(c) else ["enter"])
            elif char == "\t":
                inp.press(["tab"])
            else:
                inp.type_char(char)
            time.sleep(LETTER)
        missing = self._lost_letters(text)
        if missing:
            return missing  # Enter would send the damaged text
        if a.get("press_enter"):
            self._press(["enter"])

    @staticmethod
    def _lost_letters(text: str) -> dict:
        """A busy app can drop letters. Look at the field itself when Windows can read it."""
        def plain(value): return "".join(value.split())
        for _ in range(4):
            time.sleep(0.15)
            now = uia.focused_text()
            if now is None or plain(text) in plain(now):
                return {}
        return {"warning": "The field does not hold exactly what you typed. Letters may be lost, or the app changed them. "
                           "Enter was not pressed. Look, and correct it if it is wrong.", "field_says": now[-300:]}

    def _do_press_key(self, a, s, c): self._press(keys_of("press_key", a))
    def _do_hotkey(self, a, s, c): self._press(keys_of("hotkey", a))

    def _press(self, keys):
        if not keys:
            raise ActionError("No key was given.")
        self.cue(kind="keys", keys=[KEY_NAMES.get(k, k.upper() if len(k) <= 3 else k.title()) for k in keys])
        self.pause(self.show / 2)
        inp.press(keys)

    def _do_key_down(self, a, s, c):
        for key in keys_of("key_down", a):
            self.held.append(key)
            inp.key_down(key)

    def _do_key_up(self, a, s, c):
        for key in keys_of("key_up", a):
            inp.key_up(key)
            if key in self.held:
                self.held.remove(key)

    # Other
    def _do_wait(self, a, s, c): self.pause(min(max(float(a.get("seconds") or 1), 0), 15))
    def _do_take_screenshot(self, a, s, c): pass

    def _switch(self, item) -> dict:
        """Show an open window, and click the tab if it is a browser tab."""
        if not windows.bring_to_front(item.hwnd):
            raise ActionError(f"Windows did not allow switching to {item.title!r}. Click it on the taskbar.")
        self.check()
        if item.tab:
            r = item.control.BoundingRectangle
            if r.right <= r.left:
                raise ActionError("That tab is hidden. Use ctrl+tab to reach it.")
            x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            screen.move_aside(self.overlay(), x, y)
            self._click_at(x, y, None, item.title)
        self.pause(0.6)
        if not item.tab and item.process in windows.BROWSERS:
            return {"switched_to": item.title, "tabs_in_this_window": [t.title[:80] for t in windows.tabs(item) if not windows.hidden(t)][:40],
                    "note": "To use one of these tabs, call switch_to with the tab's name."}
        return {"switched_to": item.title}

    def _do_switch_to(self, a, s, c):
        item = windows.match_name(str(a.get("name", "")), windows.everything())
        if not item:
            raise ActionError("Nothing open has that name. Call list_open to see what is open.")
        return self._switch(item)

    def _do_list_open(self, a, s, c):
        return {"open": windows.describe(windows.everything())}

    def _do_open_app(self, a, s, c):
        if private.is_private(str(a.get("name", ""))):
            raise ActionError("The user marked this app as private.")
        already = None if a.get("new_window") else windows.match_app(str(a.get("name", "")), windows.windows())
        if already:
            return {**self._switch(already), "note": "It was already open."}
        opened = apps.open_app(str(a.get("name", "")))
        self.pause(2)
        return {"opened": opened}

    def _do_open_url(self, a, s, c):
        if private.is_private(str(a.get("url", ""))):
            raise ActionError("The user marked this site as private.")
        browser = {"chrome": "chrome", "edge": "msedge"}.get(str(a.get("browser", "")).lower(), "")
        already = None if a.get("new_tab") else windows.match_site(
            str(a.get("url", "")), [i for i in windows.everything() if not browser or i.process == browser + ".exe"])
        if already:
            return {**self._switch(already), "note": "This site was already open in a tab. Continue there. "
                                                     "Only use new_tab if the user needs a separate one."}
        apps.open_url(str(a.get("url", "")), browser)
        self.pause(2)

    def _do_list_controls(self, a, s, c):
        return {"controls": uia.list_controls(screen.foreground().hwnd, s)}
