"""Direct PC tools: safe shell commands, system health, running processes, and clipboard."""
import ctypes
import os
import re
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .. import private, safety
from ..safety import Risk
from ..win import power
from . import ToolError, tool
from .files import clean

TEXT = {"type": "string"}
MAX_OUTPUT = 12_000
MAX_TIMEOUT = 120

# Commands that only read or inspect local state without modifying anything.
READ_ONLY = re.compile(
    r"^\s*(?:"
    r"(?:git\s+(?:status|log|diff|branch|show|rev-parse|remote\s+-v|tag|ls-files))|"
    r"(?:dir|ls|pwd|whoami|hostname|ver|where|which|echo|type|cat|Get-Date|Get-Location|"
    r"Get-ChildItem|Get-Process|Get-Service|Get-NetIPAddress|ipconfig|systeminfo|tasklist|"
    r"python\s+--version|node\s+--version|dotnet\s+--version|git\s+--version|"
    r"pip\s+list|pip\s+show|npm\s+list)"
    r")(?:\s|$)",
    re.I,
)
CHAIN_OR_REDIRECT = re.compile(r"[;&|`><]|\$\(|Invoke-Expression|\biex\b", re.I)
DANGEROUS_CMD = re.compile(
    r"\b(?:rm\s+-rf|del\s+/[fsq]|rmdir\s+/s|Remove-Item.*-Recurse|format\b|diskpart|"
    r"bcdedit|reg\s+(?:delete|add)|shutdown|restart-computer|stop-computer|netsh|"
    r"Set-ExecutionPolicy|Start-Process.*-Verb\s+RunAs|schtasks|takeown|icacls|"
    r"curl\b.*\|\s*(?:sh|bash|powershell|pwsh|iex)|irm\b.*\|\s*iex)\b",
    re.I,
)
SECRET_TEXT = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _command_risk(job, a) -> Risk | None:
    cmd = str(a.get("command", "")).strip()
    if not cmd:
        return None
    if DANGEROUS_CMD.search(cmd):
        return Risk("run", f"Run a system command: {cmd[:180]}", "terminal", serious=True)
    if READ_ONLY.match(cmd) and not CHAIN_OR_REDIRECT.search(cmd):
        return None
    if safety.REMOVE.search(cmd) or safety.INSTALL.search(cmd) or safety.PAY.search(cmd):
        return Risk("run", f"Run command: {cmd[:180]}", "terminal", serious=True)
    return Risk("run", f"Run command: {cmd[:180]}", "terminal")


@tool(
    "run_command",
    "Run a Windows PowerShell command directly without opening a terminal window. Returns exit code, stdout and stderr. "
    "Read-only commands run immediately; commands that change files, install software or modify the system ask the user.",
    {
        "command": {"type": "string", "description": "The PowerShell command to run."},
        "cwd": {"type": "string", "description": "Optional working folder (full path)."},
        "timeout": {"type": "integer", "description": "Seconds to wait (default 30, max 120)."},
    },
    ["command"],
    risk=_command_risk,
    reads_outside=True,
)
def run_command(job, a):
    cmd = str(a.get("command", "")).strip()
    if not cmd:
        raise ToolError("command is required.")
    cwd = None
    if a.get("cwd"):
        folder = clean(a["cwd"])
        if not folder.is_dir():
            raise ToolError(f"{folder} is not an existing folder.")
        cwd = str(folder)
    timeout = min(max(int(a.get("timeout") or 30), 1), MAX_TIMEOUT)
    job.app = "PowerShell"
    proc = subprocess.Popen(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    deadline = time.monotonic() + timeout
    try:
        while proc.poll() is None:
            job.rest()
            if time.monotonic() > deadline:
                proc.kill()
                raise ToolError(f"Command timed out after {timeout} seconds.")
            time.sleep(0.1)
        out, err = proc.communicate(timeout=5)
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        raise
    return {
        "exit_code": proc.returncode,
        "stdout": out[:MAX_OUTPUT] + ("... (truncated)" if len(out) > MAX_OUTPUT else ""),
        "stderr": err[:MAX_OUTPUT] + ("... (truncated)" if len(err) > MAX_OUTPUT else ""),
    }


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _PowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD),
    ]


@tool("system_info", "Check PC health: memory usage, free disk space, battery status, uptime and whether the screen is locked.")
def system_info(job, a):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    mem = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    pwr = _PowerStatus()
    kernel32.GetSystemPowerStatus(ctypes.byref(pwr))
    home_drive = Path.home().anchor or "C:\\"
    disk = shutil.disk_usage(home_drive)
    uptime_s = ctypes.windll.kernel32.GetTickCount64() / 1000
    battery = (
        "no battery (desktop)" if pwr.BatteryFlag == 128 or pwr.BatteryLifePercent == 255
        else f"{pwr.BatteryLifePercent}% ({'plugged in' if pwr.ACLineStatus == 1 else 'on battery'})"
    )
    return {
        "screen_locked": power.is_screen_locked(),
        "memory_used_percent": mem.dwMemoryLoad,
        "memory_available_gb": round(mem.ullAvailPhys / (1024 ** 3), 2),
        "memory_total_gb": round(mem.ullTotalPhys / (1024 ** 3), 2),
        "disk_drive": home_drive,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "battery": battery,
        "uptime_hours": round(uptime_s / 3600, 1),
    }


@tool(
    "list_processes",
    "List running Windows applications and processes (excluding private apps), optionally filtered by name.",
    {"filter": {"type": "string", "description": "Optional substring to filter process names."}},
    [],
    reads_outside=True,
)
def list_processes(job, a):
    wanted = str(a.get("filter") or "").strip().lower()
    out = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=15, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    seen: dict[str, int] = {}
    for line in out.stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if not parts or not parts[0]:
            continue
        name = parts[0]
        if private.is_private(name):
            continue
        if wanted and wanted not in name.lower():
            continue
        seen[name] = seen.get(name, 0) + 1
    items = sorted(seen.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:80]
    return {"processes": [f"{n} ({c})" if c > 1 else n for n, c in items]}


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = (wintypes.UINT,)
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL


@tool("clipboard_get", "Read the current plain text from the Windows clipboard.", reads_outside=True)
def clipboard_get(job, a):
    if not user32.OpenClipboard(None):
        raise ToolError("Could not open the Windows clipboard right now.")
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return {"text": ""}
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return {"text": ""}
        try:
            text = ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
    if SECRET_TEXT.search(text):
        raise ToolError("The clipboard looks like it holds a card number or secret, so it was not read.")
    return {"text": text[:MAX_OUTPUT], "truncated": len(text) > MAX_OUTPUT}


@tool("clipboard_set", "Put plain text onto the Windows clipboard.", {"text": TEXT})
def clipboard_set(job, a):
    text = str(a.get("text", ""))
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        raise ToolError("Could not open the Windows clipboard right now.")
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not hmem:
            raise ToolError("Could not allocate memory for the clipboard.")
        ptr = kernel32.GlobalLock(hmem)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(hmem)
        if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
            raise ToolError("Windows rejected writing to the clipboard.")
    finally:
        user32.CloseClipboard()
    return {"ok": True, "characters": len(text)}
