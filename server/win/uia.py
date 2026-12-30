"""Reads real buttons and fields through Windows UI Automation."""
import time
from dataclasses import dataclass, field

import uiautomation as auto

INTERACTIVE = {"ButtonControl", "EditControl", "HyperlinkControl", "MenuItemControl", "ListItemControl",
               "CheckBoxControl", "ComboBoxControl", "TabItemControl", "RadioButtonControl",
               "TreeItemControl", "SplitButtonControl", "DataItemControl", "DocumentControl"}
INNER = {"TextControl", "ImageControl", "GroupControl", "CustomControl"}
ACTIONABLE = {"ButtonControl", "HyperlinkControl", "MenuItemControl", "SplitButtonControl"}


@dataclass(frozen=True)
class Element:
    name: str = ""
    kind: str = ""
    password: bool = False
    rect: tuple = field(default=(), compare=False)  # on screen, for the outline


def thread_context():
    return auto.UIAutomationInitializerInThread()


def _describe(control) -> Element:
    if not control:
        return Element()
    password = control.ControlTypeName == "EditControl" and bool(control.IsPassword)
    r = control.BoundingRectangle
    return Element((control.Name or "").strip(), control.ControlTypeName, password, (r.left, r.top, r.right, r.bottom))


def element_at(x: int, y: int) -> Element:
    try:
        control = auto.ControlFromPoint(x, y)
        # An icon or label inside a button should count as the button.
        parent = control
        for _ in range(4):
            if not parent or parent.ControlTypeName in ACTIONABLE:
                break
            if parent.ControlTypeName not in INNER:
                parent = None
                break
            parent = parent.GetParentControl()
        if parent and parent.ControlTypeName in ACTIONABLE:
            control = parent
        return _describe(control)
    except Exception:  # apps can vanish or refuse automation mid-call
        return Element()


def focused() -> Element:
    try:
        return _describe(auto.GetFocusedControl())
    except Exception:
        return Element()


def focused_text() -> str | None:
    """What the field with the keyboard holds, or None when Windows can't read it."""
    try:
        control = auto.GetFocusedControl()
        if control.ControlTypeName not in ("EditControl", "DocumentControl") or control.IsPassword:
            return None
        if pattern := control.GetPattern(auto.PatternId.TextPattern):
            return pattern.DocumentRange.GetText(-1)
        return control.GetValuePattern().Value
    except Exception:
        return None


def list_controls(hwnd: int, shot, limit=120, budget=3.0) -> list[dict]:
    found, deadline = [], time.monotonic() + budget
    root = auto.ControlFromHandle(hwnd)
    if not root:
        return found
    for control, _ in auto.WalkControl(root, maxDepth=30):
        if len(found) >= limit or time.monotonic() > deadline:
            break
        try:
            if control.ControlTypeName not in INTERACTIVE or not control.Name or control.IsOffscreen:
                continue
            r = control.BoundingRectangle
            x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            if r.right > r.left and shot.contains(x, y):
                gx, gy = shot.to_grid(x, y)
                found.append({"type": control.ControlTypeName.removesuffix("Control"),
                              "name": control.Name[:80], "x": gx, "y": gy})
        except Exception:
            continue
    return found


def find(hwnd: int, name: str, budget=4.0):
    """The visible control with this name: the exact name first, then one that starts with or contains it."""
    wanted, best, deadline = " ".join(name.lower().split()), None, time.monotonic() + budget
    root = auto.ControlFromHandle(hwnd)
    if not root or not wanted:
        return None
    for control, _ in auto.WalkControl(root, maxDepth=40):
        if time.monotonic() > deadline:
            break
        try:
            label = " ".join((control.Name or "").lower().split())
            if not label or wanted not in label or control.IsOffscreen:
                continue
            kind = control.ControlTypeName
            if kind not in INTERACTIVE | INNER or kind == "DocumentControl":
                continue
            r = control.BoundingRectangle
            if r.right <= r.left or r.bottom <= r.top:
                continue
            rank = (0 if label == wanted else 1 if label.startswith(wanted) else 2, kind not in INTERACTIVE, len(label))
            if best is None or rank < best[0]:
                best = (rank, control, _describe(control))
                if rank[:2] == (0, False):
                    break
        except Exception:
            continue
    return best and best[2]


def has_password(hwnd: int, budget=1.5) -> bool:
    deadline = time.monotonic() + budget
    try:
        for control, _ in auto.WalkControl(auto.ControlFromHandle(hwnd), maxDepth=40):
            if control.ControlTypeName == "EditControl" and control.IsPassword:
                return True
            if time.monotonic() > deadline:
                break
    except Exception:
        pass
    return False


def page(hwnd: int):
    """The web page inside a browser window, without its tabs and toolbar, or None."""
    best, size = None, 0
    try:
        for which in ({"AutomationId": "RootWebArea"}, {}):  # Chrome and Edge name the real page, Firefox does not
            for number in range(1, 5):  # browsers also have small or empty pages of their own
                found = auto.ControlFromHandle(hwnd).DocumentControl(searchDepth=16, foundIndex=number, **which)
                if not found.Exists(0, 0):
                    break
                r = found.BoundingRectangle
                area = max(r.right - r.left, 0) * max(r.bottom - r.top, 0)
                if area > size:
                    best, size = found, area
            if best:
                break
    except Exception:
        pass
    return best


def visible_text(hwnd: int, limit=3000, budget=2.5, root=None) -> str:
    """Names and texts in a window, so a result can be checked without a picture."""
    found, size, deadline = [], 0, time.monotonic() + budget
    try:
        for control, _ in auto.WalkControl(root or auto.ControlFromHandle(hwnd), maxDepth=40):
            if size > limit or time.monotonic() > deadline:
                break
            if control.ControlTypeName == "EditControl" and control.IsPassword:
                continue
            text = (control.Name or "").strip()
            if control.ControlTypeName in ("EditControl", "DocumentControl"):
                try:
                    text = f"{text}: {control.GetValuePattern().Value[:600]}"
                except Exception:
                    pass
            if text and (not found or found[-1] != text):
                found.append(text[:600])
                size += len(found[-1])
    except Exception:
        pass
    return "\n".join(found)[:limit]
