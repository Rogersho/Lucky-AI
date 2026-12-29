"""Decides which actions need the user's approval. Pure logic, so it can be tested without a screen."""
import re
from dataclasses import dataclass

from .win.uia import ACTIONABLE, Element

VERBS = (r"send|submit|delete|remove|erase|buy|purchase|pay|checkout|check out|place (?:your )?order|order now|"
         r"post|publish|tweet|reply|forward|confirm|transfer|donate|subscribe|unsubscribe|uninstall|install|"
         r"format|sign out|log out|accept|agree|empty recycle bin|discard|don.?t save|overwrite|replace|yes|"
         r"share|call|book now|reserve|"
         r"envoyer|supprimer|acheter|payer|commander|publier|confirmer|accepter|oui|"
         r"ohereza|siba|emeza|ishyura|gura|yego")
RISKY = re.compile(rf"\b(?:{VERBS})\b", re.I)
RISKY_INTENT = re.compile(
    rf"^\W*(?:now |then |finally )?(?:{VERBS})\b|\b(?:{VERBS})\b\W+(?:\w+\W+)?(?:button|icon|link|option|key)\b",
    re.I)
MESSAGING = re.compile(r"whatsapp|telegram|messenger|instagram|signal|slack|discord|teams|messages|wechat|chat|claude|gemini|copilot", re.I)
TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "bash.exe", "mintty.exe"}
MAIL = {"outlook.exe", "olk.exe", "thunderbird.exe"}
# Apps where Enter only edits or navigates. Anywhere else it might send something, so Lucky AI asks.
ENTER_IS_SAFE = {"winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "notepad.exe", "wordpad.exe",
                 "explorer.exe", "calculatorapp.exe", "applicationframehost.exe", "searchhost.exe",
                 "startmenuexperiencehost.exe", "systemsettings.exe"}
SEARCH = re.compile(r"search|address|recherch|shakisha|url", re.I)
PROGRAM = re.compile(r"\.(exe|msi|bat|cmd|ps1|vbs|js|reg|scr)\b", re.I)

CLICKS = {"click", "double_click", "triple_click", "middle_click", "mouse_down"}


@dataclass(frozen=True)
class Context:
    process: str = ""
    title: str = ""
    target: Element = Element()   # what is under the mouse
    focus: Element = Element()    # what has the keyboard
    held: frozenset = frozenset()


def is_messaging(ctx: Context) -> bool:
    return bool(MESSAGING.search(ctx.process) or MESSAGING.search(ctx.title))


def is_terminal(ctx: Context) -> bool:
    return ctx.process in TERMINALS


def _click_reason(name: str, args: dict, ctx: Context) -> str | None:
    el, intent = ctx.target, str(args.get("intent", ""))
    if el.kind in ACTIONABLE and len(el.name) <= 60 and RISKY.search(el.name):
        return f'Press "{el.name}"'
    if RISKY_INTENT.search(intent):
        return intent
    # Unlabelled target: the model's stated intent is the only clue.
    if (el.kind not in ACTIONABLE | {"EditControl", "ListItemControl", "TabItemControl"} or not el.name) \
            and RISKY.search(intent):
        return intent
    if name == "double_click" and ctx.process == "explorer.exe" and PROGRAM.search(el.name):
        return f"Run {el.name}"
    return None


def _enter_reason(ctx: Context) -> str | None:
    if is_messaging(ctx) and not SEARCH.search(ctx.focus.name):
        return "Press Enter, which may send the message"
    if is_terminal(ctx):
        return "Run a command in the terminal"
    if ctx.process == "explorer.exe" and ctx.title.lower() in ("run", "exécuter"):
        return "Run a command"
    if ctx.process == "explorer.exe" and PROGRAM.search(ctx.focus.name):
        return f"Run {ctx.focus.name}"
    if ctx.focus.kind in ACTIONABLE and RISKY.search(ctx.focus.name):
        return f'Press "{ctx.focus.name}"'
    if ctx.process not in ENTER_IS_SAFE and not SEARCH.search(ctx.focus.name):
        return "Press Enter, which may send or submit this"
    return None


def _keys_reason(keys: set[str], ctx: Context) -> str | None:
    keys = keys | ctx.held
    if "enter" in keys:
        if keys & {"ctrl", "alt"}:
            return "Press a send shortcut"
        if keys == {"shift", "enter"} and not is_terminal(ctx):
            return None
        return _enter_reason(ctx)
    if "space" in keys and ctx.focus.kind in ACTIONABLE and RISKY.search(ctx.focus.name):
        return f'Press "{ctx.focus.name}"'
    if "delete" in keys and ("shift" in keys or ctx.process in MAIL | {"explorer.exe"}):
        return "Delete the selected item"
    if ctx.process == "explorer.exe" and {"ctrl", "d"} <= keys:
        return "Delete the selected item"
    if ctx.process in MAIL and {"alt", "s"} <= keys:
        return "Send the email"
    return None


def approval_reason(name: str, args: dict, keys: list[str], ctx: Context) -> str | None:
    """Return a short description if the user must approve, otherwise None."""
    decision = args.get("safety_decision")
    if isinstance(decision, dict) and decision.get("decision") == "require_confirmation":
        return str(decision.get("explanation") or args.get("intent") or "Continue with this step")
    if name in CLICKS:
        return _click_reason(name, args, ctx)
    if name == "drag_and_drop" and ctx.process == "explorer.exe":
        return "Move files by dragging"
    if name == "type":
        text = str(args.get("text", ""))
        if args.get("press_enter") or ("\n" in text and (
                is_terminal(ctx) or (ctx.process not in ENTER_IS_SAFE and not is_messaging(ctx)))):
            return _enter_reason(ctx)
    if name in ("press_key", "hotkey", "key_down"):
        return _keys_reason(set(keys), ctx)
    if name == "open_app" and re.search(r"uninstall|désinstall", str(args.get("name", "")), re.I):
        return f"Open {args['name']}"
    return None
