"""The Lucky AI browser against a small page of our own, without the internet. Run: python -m tests.browser_check"""
import http.server
import tempfile
import threading
from pathlib import Path

from server import config

folder = Path(tempfile.mkdtemp(prefix="lucky-browser-"))
config.DATA, config.FILE = folder / "data", folder / "data" / "config.json"
from server.tools import REGISTRY, ToolError  # noqa: E402
from server.tools.browser import BROWSER  # noqa: E402
from tests.test_tools import FakeJob  # noqa: E402

PAGE = b"""<!doctype html><meta charset=utf-8><title>Test shop</title><h1>Contact</h1>
<form onsubmit="event.preventDefault();document.getElementById('out').innerText='Thanks '+n.value+' '+c.value+' '+(t.checked?'yes':'no')">
<label for=n>Your name</label><input id=n><label>City <select id=c><option>Kigali<option>Paris</select></label>
<label><input type=checkbox id=t> Terms</label><input type=password id=p aria-label=Password><input type=file id=f aria-label=Photo onchange="document.getElementById('out').innerText=this.files[0].name">
<button>Send message</button></form><button onclick="document.getElementById('out').innerText='clicked'">Harmless</button><button>Buy now</button>
<a href="/two" target=_blank>Second page</a><button onclick="setTimeout(()=>{if(confirm('Really?'))document.getElementById('out').innerText='confirmed'},50)">Question</button><p id=out></p>
<div style="display:none"><button>Hidden</button></div>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<title>Page two</title>Second text" if self.path == "/two" else PAGE)

    def log_message(self, *_): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()
job = FakeJob()
BROWSER.headless = True


def use(name, /, **a): return REGISTRY[name].run(job, a)
def risk(name, /, **a): return REGISTRY[name].risk(job, a)


try:
    page = use("browser_open", url=f"http://127.0.0.1:{web.server_port}/")
    number = {line.split("] ")[1].split(" = ")[0]: int(line[1:line.index("]")]) for line in page["controls"]}
    find = lambda words: next(n for name, n in number.items() if words in name)
    assert not any("Hidden" in n for n in number), number
    page = use("browser_fill", fields=[{"number": find("Your name"), "value": "Zoé"}, {"number": find("City"), "value": "Paris"}, {"number": find("Terms"), "value": "on"}])
    assert risk("browser_click", number=find("Send message")).action == "send"
    buy, harmless = risk("browser_click", number=find("Buy now")), risk("browser_click", number=find("Harmless"))
    assert buy.serious and harmless is None, (buy, harmless)
    sent = use("browser_click", number=find("Send message"))
    assert "Thanks Zoé Paris yes" in sent["text"], sent
    assert "clicked" in use("browser_click", number=find("Harmless"))["text"]
    try:
        use("browser_fill", fields=[{"number": find("Password"), "value": "x"}])
        raise SystemExit("typed a password")
    except ToolError:
        pass
    (folder / "cat.png").write_bytes(b"x")
    assert risk("browser_upload", number=find("Photo"), path=str(folder / "cat.png")).serious
    assert "cat.png" in use("browser_upload", number=find("Photo"), path=str(folder / "cat.png"))["text"]
    asked = use("browser_click", number=find("Question"))
    assert asked.get("question_on_page") == "Really?" or BROWSER.dialog, asked
    assert "confirmed" in use("browser_tab", action="accept")["text"]
    page = use("browser_click", number=find("Second page"))
    assert page["title"] == "Page two" and len(page["tabs"]) == 2, page
    assert use("browser_tab", action="switch", name="shop")["title"] == "Test shop"
    for bad in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "chrome://settings"):
        try:
            use("browser_open", url=bad)
            raise SystemExit(f"opened {bad}")
        except ToolError:
            pass
    print("ALL BROWSER CHECKS PASSED")
finally:
    if BROWSER.socket:
        BROWSER.call("Browser.close")
