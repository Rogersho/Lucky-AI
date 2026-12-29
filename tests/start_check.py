"""Starts the real app the way start.bat does, on a copy of the data folder: python -m tests.start_check <LuckyAI.exe> <dotnet> <folder>"""
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

exe, dotnet, data = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
begin = time.monotonic()
app = subprocess.Popen([exe], env={**os.environ, "DOTNET_ROOT": dotnet, "LUCKY_AI_DATA": str(data)})
try:
    for _ in range(120):
        try:
            head = {"Authorization": f"Bearer {(data / 'token').read_text().strip()}"}
            config = httpx.get("http://127.0.0.1:8765/api/config", headers=head).raise_for_status().json()
            break
        except (OSError, httpx.HTTPError):
            time.sleep(0.25)
    print(f"server answers after {time.monotonic() - begin:.1f} s, provider {config['active']}, keys {config['settings']['key_stop']} and {config['settings']['key_pause']}")
    tasks = httpx.get("http://127.0.0.1:8765/api/history", headers=head).json()
    print("old tasks kept:", len(tasks))
    second = subprocess.Popen([exe], env={**os.environ, "DOTNET_ROOT": dotnet, "LUCKY_AI_DATA": str(data)})
    second.wait(15)
    print("a second start only shows the first one:", second.returncode is not None and app.poll() is None)
    print("refused without the token:", httpx.get("http://127.0.0.1:8765/api/config").status_code == 401)
    httpx.post("http://127.0.0.1:8765/api/shutdown", headers=head)
    time.sleep(2.5)
    try:
        httpx.get("http://127.0.0.1:8765/api/config", headers=head)
        print("the server comes back by itself when it stops, as long as the window is open: yes")
        httpx.post("http://127.0.0.1:8765/api/shutdown", headers=head)
    except httpx.HTTPError:
        print("the server stopped")
finally:
    app.kill()
    time.sleep(1)
    try:
        httpx.post("http://127.0.0.1:8765/api/shutdown", headers=head)
    except httpx.HTTPError:
        pass
