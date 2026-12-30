"""Opens Start menu apps and web links."""
import difflib
import json
import os
import subprocess
from functools import lru_cache
from urllib.parse import urlparse


@lru_cache(maxsize=1)
def start_apps() -> dict[str, str]:
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "ConvertTo-Json @(Get-StartApps | Select-Object Name,AppID)")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                         timeout=30, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return {a["Name"]: a["AppID"] for a in json.loads(out.stdout.decode("utf-8"))}


def find_app(name: str, apps: dict[str, str]) -> str | None:
    wanted = name.strip().lower()
    lower = {n.lower(): n for n in apps}
    if wanted in lower:
        return lower[wanted]
    partial = sorted((n for n in lower if wanted and wanted in n), key=len)
    if partial:
        return lower[partial[0]]
    close = difflib.get_close_matches(wanted, lower, n=1, cutoff=0.8)
    return lower[close[0]] if close else None


def open_app(name: str) -> str:
    apps = start_apps()
    match = find_app(name, apps)
    if not match:
        raise ValueError(f"'{name}' is not installed. Try its website instead.")
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{apps[match]}"])
    return match


def open_url(url: str, browser: str = "") -> None:
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only http and https links can be opened.")
    if browser in ("chrome", "msedge"):
        try:
            os.startfile(browser + ".exe", "open", url)
            return
        except OSError:
            pass  # not installed, so the normal browser is used
    os.startfile(url)
