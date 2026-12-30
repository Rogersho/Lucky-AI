"""Direct tools: jobs Windows, Office or a web page can do without clicking.

Each tool says how risky it is, and the job asks the user before running it. To add one, use @tool in a module here."""
from dataclasses import dataclass
from typing import Callable

from ..safety import Risk


class ToolError(Exception):
    """A problem the AI can read and work around."""


@dataclass(frozen=True)
class Tool:
    spec: dict
    run: Callable                 # run(job, args) -> dict
    risk: Callable                # risk(job, args) -> Risk | None
    reads_outside: bool = False   # its result can contain text written by strangers


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, props: dict | None = None, required: list[str] | None = None,
         risk: Callable = lambda job, args: None, reads_outside: bool = False):
    from ..providers import base

    def add(function):
        REGISTRY[name] = Tool(base.tool(name, description, props, required), function, risk, reads_outside)
        return function
    return add


def specs() -> list[dict]:
    return [t.spec for t in REGISTRY.values()]


__all__ = ["REGISTRY", "Risk", "Tool", "ToolError", "specs", "tool"]
from . import browser, documents, files, office, phone, system  # noqa: E402,F401  registers the tools
