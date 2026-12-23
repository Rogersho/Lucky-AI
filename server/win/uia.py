"""Reads real buttons and fields through Windows UI Automation."""
import time
from dataclasses import dataclass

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


def thread_context():
    return auto.UIAutomationInitializerInThread()


def _describe(control) -> Element:
    if not control:
        return Element()
    password = control.ControlTypeName == "EditControl" and bool(control.IsPassword)
    return Element((control.Name or "").strip(), control.ControlTypeName, password)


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
