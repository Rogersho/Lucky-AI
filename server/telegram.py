"""Lucky AI on the user's phone, through a Telegram bot of their own.

Only one person can use it: whoever sent the one-time code from Settings. Everyone else is ignored. The bot asks
Telegram for news itself, so nothing on this computer is open to the internet."""
import json
import logging
import queue
import re
import secrets
import threading
import time
from pathlib import Path

import httpx

from . import config, history

log = logging.getLogger("lucky_ai.telegram")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its normal log lines contain the bot's token

API = "https://api.telegram.org"
KEY = "telegram"             # the name of the token in Windows Credential Manager
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_SECONDS = 15 * 60
LATE = 45                    # seconds before a question of a task that began on the PC also goes to the phone
EDIT_EVERY = 3
OLD = 120                    # a message from longer before the start is not carried out
BIGGEST_IN, BIGGEST_OUT = 20_000_000, 50_000_000  # Telegram's own limits for bots
YES_NO = re.compile(r"(yes|yeah|yep|ok|okay|sure|go|allow|approve|no|nope|deny|don't)[\s.!]*", re.I)
ALLOW_ALL = re.compile(r"(please )?(approve|allow|confirm|accept) (all|everything)( (in|for) this (session|conversation|chat))?[\s.!]*", re.I)
ALL_ON = """Allow all is on. I start plans and do normal steps without asking, also sending and deleting.

I still ask before I pay, install something, change security settings, open files with passwords, run a dangerous \
command or send to someone I can't confirm, and when a page or file tries to give me orders.

It ends with /ask, with /new, or when Lucky AI restarts."""
SECRET = re.compile(r"pass(word|code|phrase)|\bpin\b|verification|one-time|\b2fa\b|\bcode\b", re.I)
HELP = """Write what you want done, like a normal chat. While a task works, your message changes that task.

/status  what is running
/screen  a picture of the PC's screen
/pause and /continue
/stop  stop everything
/allowall  do everything without asking, in this session
/ask  ask me again before risky steps
/new  forget the earlier conversation

You can also send me a file or picture with a few words about what to do with it.
Never send passwords or codes here."""
COMMANDS = [("status", "What is running"), ("screen", "Picture of the PC's screen"), ("pause", "Pause"),
            ("continue", "Continue"), ("stop", "Stop everything"),
            ("allowall", "Don't ask me in this session"), ("ask", "Ask me again before risky steps"),
            ("new", "Forget the earlier conversation"), ("help", "Help")]


class Refused(Exception):
    """Telegram said no. The text never contains the token."""

    def __init__(self, code: int, text: str, wait: float = 0):
        super().__init__(text)
        self.code, self.wait = code, wait


saving = threading.RLock()


def saved() -> dict:
    """Who is linked. A file of its own, because it changes with every message and must not disturb the settings."""
    with saving:
        try:
            return json.loads((config.DATA / "telegram.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}


def save(**changes) -> None:
    with saving:
        data = {**saved(), **changes}
        config.DATA.mkdir(parents=True, exist_ok=True)
        temp = config.DATA / "telegram.tmp"
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(config.DATA / "telegram.json")


def pieces(text: str, size=3900) -> list[str]:
    """Telegram takes at most 4096 letters in one message."""
    found = []
    while len(text) > size:
        cut = max(text.rfind("\n", 0, size), text.rfind(" ", 0, size))
        cut = cut if cut > size // 2 else size
        found.append(text[:cut])
        text = text[cut:].lstrip()
    return [*found, text] if text else found


def buttons(*rows) -> dict:
    return {"inline_keyboard": [[{"text": t[:60], "callback_data": d} for t, d in row] for row in rows if row]}


class Bot:
    def __init__(self, agent, on_change=lambda: None, transport=None):
        self.agent, self.on_change, self.transport = agent, on_change, transport
        self.closing, self.problem, self.name = threading.Event(), "", ""
        self.code, self.code_until = "", 0.0
        self.out: queue.Queue = queue.Queue()
        self.mine: dict[int, dict] = {}      # tasks that began on the phone: {task: its progress message}
        self.away: set[int] = set()          # planned tasks: only their report is sent
        self.asked: dict[int, dict] = {}     # open questions on the phone: {task: message}
        self.later: dict[int, tuple] = {}    # questions of tasks from the PC: {task: (when, event)}
        self.quiet: dict[int, dict] = {}     # from the phone and not working on the PC yet: {task: its "started" event}
        self.file = ""                       # a file that came without words
        self.threads: list[threading.Thread] = []

    # On and off
    def start(self) -> None:
        self.stop()
        token = config.get_key(KEY) if saved().get("on") else ""
        if not token:
            return
        self.closing, self.problem = threading.Event(), ""
        self.out = queue.Queue()
        self.mine, self.away, self.asked, self.later = {}, set(), {}, {}
        self.threads = [threading.Thread(target=target, args=(token, self.closing, self.out), daemon=True, name=f"telegram-{name}")
                        for name, target in (("in", self._listen), ("out", self._deliver))]
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        self.closing.set()
        self.threads = []
        if self.quiet:  # nobody could answer these on the phone any more, so the PC shows them
            self.quiet = {}
            self.agent.emit(self.agent.snapshot())

    @property
    def on(self) -> bool:
        return bool(self.threads) and not self.closing.is_set()

    def linked(self) -> bool:
        return self.on and bool(saved().get("user"))

    def new_code(self) -> str:
        self.code = "".join(secrets.choice(LETTERS) for _ in range(10))
        self.code_until = time.time() + CODE_SECONDS
        return self.code

    def status(self) -> dict:
        me = saved()
        linked = bool(me.get("user"))
        if self.on and not linked and (not self.code or time.time() > self.code_until - 60):
            self.new_code()
        return {"on": self.on, "has_token": bool(config.get_key(KEY)), "bot": me.get("bot", ""), "problem": self.problem,
                "linked": me.get("name", "") if linked else "",
                "code": self.code if self.on and not linked else "",
                "link": f"https://t.me/{me['bot']}?start={self.code}" if self.on and not linked and me.get("bot") else ""}

    def use(self, token: str) -> str:
        """A new token from Settings. Returns a problem the user can read, or ''."""
        if not re.fullmatch(r"\d{5,20}:[\w-]{20,100}", token):
            return "That is not a bot token. BotFather gives one like 123456789:ABC…"
        try:
            with self._client() as client:
                me = self._call(client, token, "getMe")
                if self._call(client, token, "getWebhookInfo").get("url"):
                    return "Another program already uses this bot. Make a new bot for Lucky AI."
        except Refused as error:
            return "Telegram does not accept this token. Copy it again from BotFather." if error.code in (401, 404) else str(error)
        except httpx.HTTPError:
            return "Telegram could not be reached. Check the internet."
        self.stop()
        config.set_key(KEY, token)
        save(on=True, bot=me.get("username", ""), user=0, chat=0, name="", offset=0)
        self.code = ""
        self.start()
        return ""

    def forget(self, token_too=False) -> None:
        """Unlink the phone. With `token_too` the bot is removed from Lucky AI as well."""
        self.stop()
        save(user=0, chat=0, name="")
        self.code = ""
        if token_too:
            config.set_key(KEY, "")
            save(on=False, bot="", offset=0)
        self.start()

    # Telegram's web address
    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(40, connect=10), transport=self.transport)

    @staticmethod
    def _call(client, token: str, method: str, files=None, **data) -> dict:
        address = f"{API}/bot{token}/{method}"
        answer = client.post(address, data=data, files=files) if files else client.post(address, json=data)
        try:
            body = answer.json()
        except ValueError:
            body = {}
        if not body.get("ok"):
            wait = (body.get("parameters") or {}).get("retry_after", 0)
            raise Refused(answer.status_code, str(body.get("description") or "Telegram did not answer properly.")[:200], wait)
        return body["result"]

    # What comes in
    def _listen(self, token: str, closing: threading.Event, _) -> None:
        began, wait, missed, menu = time.time(), 1, 0, False
        with self._client() as client:
            while not closing.is_set():
                try:
                    if not menu:  # at every start, because a new version can have new commands
                        self._call(client, token, "setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
                        menu = True
                    news = self._call(client, token, "getUpdates", offset=saved().get("offset", 0), timeout=25,
                                      allowed_updates=["message", "callback_query"])
                    if self.problem:
                        self.problem = ""
                        self.on_change()
                    wait = 1
                except (Refused, httpx.HTTPError) as error:
                    code = getattr(error, "code", 0)
                    problem = {401: "Telegram no longer accepts the bot's token.",
                               409: "Another program uses this bot at the same time."}.get(code, "Telegram cannot be reached now.")
                    if problem != self.problem and not closing.is_set():
                        log.warning("Telegram: %s %s", type(error).__name__, code)
                        self.problem = problem
                        self.on_change()
                    if code == 401:
                        return
                    closing.wait(max(wait, getattr(error, "wait", 0)))
                    wait = min(wait * 2, 60)
                    continue
                for update in news:
                    if closing.is_set():
                        return
                    save(offset=update["update_id"] + 1)  # first, so a crash can never do the same thing twice
                    message = update.get("message") or {}
                    if message and message.get("date", began) < began - OLD:
                        missed += self._from_user(message.get("from"), message.get("chat"))
                        continue
                    try:
                        self._take(client, token, update)
                    except Exception as error:
                        log.warning("A Telegram message failed: %s", type(error).__name__)
                        self.say("Something went wrong with that message. Please try again.")
                if missed:
                    self.say(f"I was off, so I did not do {'your last message' if missed == 1 else f'your last {missed} messages'}. "
                             "Send it again if you still want it.")
                    missed = 0

    @staticmethod
    def _from_user(sender, chat) -> bool:
        me = saved()
        return bool(me.get("user")) and (sender or {}).get("id") == me["user"] and (chat or {}).get("id") == me.get("chat") \
            and (chat or {}).get("type") == "private"

    def _take(self, client, token: str, update: dict) -> None:
        if press := update.get("callback_query"):
            if not self._from_user(press.get("from"), (press.get("message") or {}).get("chat")):
                return
            note = self._pressed(str(press.get("data", "")))
            try:
                self._call(client, token, "answerCallbackQuery", callback_query_id=press["id"], text=note)
            except (Refused, httpx.HTTPError):
                pass  # only the small note on the button is missing
            return
        message = update.get("message") or {}
        sender, chat = message.get("from") or {}, message.get("chat") or {}
        text = str(message.get("text") or message.get("caption") or "").strip()[:8000]
        if not saved().get("user"):
            self._link(sender, chat, text)
        elif self._from_user(sender, chat):
            self._chat(client, token, message, text)

    def _link(self, sender: dict, chat: dict, text: str) -> None:
        given = text.removeprefix("/start").strip().upper()
        if chat.get("type") != "private" or not self.code or time.time() > self.code_until \
                or not secrets.compare_digest(given.encode(), self.code.encode()):
            return  # no answer, so a stranger learns nothing
        self.code = ""
        name = " ".join(str(sender.get(k, "")) for k in ("first_name", "last_name")).strip()[:60]
        save(user=sender["id"], chat=chat["id"], name=name or "Your phone")
        self.say("Linked. This bot now only listens to you.\n\n" + HELP)
        self.on_change()

    def _chat(self, client, token: str, message: dict, text: str) -> None:
        word = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        attached = message.get("document") or (message.get("photo") or [None])[-1]
        if word:
            return self._command(word)
        if attached:
            path = self._download(client, token, attached)
            if not path or not text:
                self.file = path or self.file
                if path:
                    self.say(f"Saved as {path}\nWhat should I do with it?")
                return
            text = f"{text}\n\nThe file I sent: {path}"
        elif not text:
            return self.say("I can read text, files and pictures here, but no voice messages.")
        elif self.file:
            text, self.file = f"{text}\n\nThe file I sent: {self.file}", ""
        if ALLOW_ALL.fullmatch(text):
            return self._allow_all()
        waiting = [j for j in self.agent.ordered() if j.pending and j.pending["type"] == "approval"]
        if waiting and YES_NO.fullmatch(text):
            self._ask(waiting[0].pending)  # a word can be about anything, a button cannot
            return self.say("Please press a button, so I'm sure which step you mean.")
        self.agent.say(text, waiting[0].id if waiting else 0)

    def _download(self, client, token: str, attached: dict) -> str:
        if attached.get("file_size", 0) > BIGGEST_IN:
            self.say("That file is over 20 MB. Telegram does not let bots fetch it.")
            return ""
        info = self._call(client, token, "getFile", file_id=attached["file_id"])
        name = Path(str(attached.get("file_name") or info["file_path"]).replace("\\", "/")).name
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[-120:] or "file"
        folder = config.tasks_folder().parent / "From Telegram"
        folder.mkdir(parents=True, exist_ok=True)
        path, n = folder / name, 1
        while path.exists():
            n += 1
            path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        answer = client.get(f"{API}/file/bot{token}/{info['file_path']}")
        if answer.status_code != 200 or len(answer.content) > BIGGEST_IN:
            self.say("The file could not be fetched. Please send it again.")
            return ""
        path.write_bytes(answer.content)
        return str(path)

    def _allow_all(self) -> None:
        self.agent.set_approve_all(True)
        self.say(ALL_ON)
        for job in self.agent.ordered():  # what already waits, except the serious steps
            asked = job.pending or {}
            if asked.get("type") == "plan":
                self.agent.agree(asked["id"])
            elif asked.get("type") == "approval" and asked.get("can_approve_all"):
                self.agent.approve(asked["id"], True)

    def _command(self, word: str) -> None:
        agent = self.agent
        if word == "/stop":
            running = len(agent.jobs)
            agent.stop()
            self.say("Stopping." if running else "Nothing is running.")
        elif word in ("/pause", "/continue"):
            agent.pause(word == "/pause")
            self.say(("Paused." if word == "/pause" else "Continuing.") if agent.jobs else "Nothing is running.")
        elif word == "/allowall":
            self._allow_all()
        elif word == "/ask":
            agent.set_approve_all(False)
            self.say("I ask you again before risky steps.")
        elif word == "/screen":
            self.screen()
        elif word == "/new":
            if agent.jobs:
                return self.say("A task is still running. Stop it first.")
            agent.new_conversation()
            self.say("New conversation. What should I do?")
        elif word == "/status":
            views = [j.view() for j in agent.ordered()]
            self.say("\n\n".join(self._progress(v) for v in views) if views else
                     f"Nothing is running. Today: ${history.today()['cost']:.2f}")
            if agent.approve_all:
                self.say("Allow all is on. /ask turns it off.")
            for job in agent.ordered():
                if job.pending:
                    self._ask(job.pending)
        else:
            self.say(HELP)

    def screen(self) -> None:
        try:
            self.out.put(("photo", self.agent.capture().png))
        except OSError:
            self.say("I can't see the screen. Windows is probably locked.")

    def _pressed(self, data: str) -> str:
        """A button. It only counts for the very question it was made for."""
        kind, _, rest = data.partition(":")
        number, _, choice = rest.partition(":")
        if kind in ("pause", "go", "stop") and number.isdigit():
            if int(number) not in self.agent.jobs:
                return "This task is over."
            if kind == "stop":
                self.agent.stop(int(number))
            else:
                self.agent.pause(kind == "pause", int(number))
            return {"pause": "Paused", "go": "Continuing", "stop": "Stopping"}[kind]
        if kind == "screen":
            self.screen()
            return ""
        job = next((j for j in self.agent.ordered() if j.pending and j.pending["id"] == number), None)
        asked = job.pending if job else None
        if not asked:
            return "This question is closed."
        if choice == "all" and (kind == "plan" == asked["type"] or kind == "ok" and asked.get("can_approve_all")):
            self._allow_all()
            return "Allow all is on"
        if kind == "ok" and asked["type"] == "approval" and choice in ("yes", "always", "no"):
            self.agent.approve(number, choice != "no", always=choice == "always")
            return "Not allowed" if choice == "no" else "Allowed"
        if kind == "plan" and asked["type"] == "plan":
            if choice == "yes":
                self.agent.agree(number)
                return "Started"
            self.agent.stop(job.id)
            return "Cancelled"
        if kind == "say" and asked["type"] == "question" and choice.isdigit() and int(choice) < len(asked["options"]):
            self.agent.answer(number, text=asked["options"][int(choice)])
            return asked["options"][int(choice)][:100]
        return "This question is closed."

    # What goes out
    def say(self, text: str, **more) -> None:
        self.out.put(("text", text, more))

    def event(self, e: dict) -> None:
        """Everything the app's own window also hears. Must be quick: sending happens in another thread."""
        if not self.on:
            return
        kind, task, here = e["type"], e.get("task", 0), threading.current_thread().name
        if kind == "started":
            job = self.agent.jobs.get(task)
            if here == "telegram-in" or here in {f"job-{n}" for n in self.mine}:
                self.mine[task] = {}
                self.quiet[task] = dict(e)
            elif job and job.away:
                self.away.add(task)
        elif kind == "task" and task in self.mine:
            self.mine[task]["view"] = e["view"]  # the last one shows how it ended
        elif kind in ("plan", "question", "approval"):
            if task in self.mine:
                self._ask(e)
            else:
                self.later[task] = (time.monotonic() + LATE, dict(e))
        elif kind == "closed":
            self.later.pop(task, None)
            self.out.put(("closed", task))
        elif kind == "blanks" and here == "telegram-in":
            self.say(f"The saved task \"{e['name']}\" needs: {', '.join(e['blanks'])}. Write the whole request with those filled in.")
        elif kind == "finished":
            self.later.pop(task, None)
            if task in self.mine or task in self.away:
                self.out.put(("finished", task, e))

    def for_pc(self, e: dict) -> list[dict]:
        """What the PC's window hears of an event. A chat from the phone stays on the phone, and a task from there
        appears on the PC when it starts to work."""
        kind, task = e["type"], e.get("task", 0)
        if kind == "blanks" and threading.current_thread().name == "telegram-in":
            return []
        if task not in self.quiet:
            return [e]
        if kind == "task" and e["view"]["state"] == "working":
            return [self.quiet.pop(task), e]
        if kind == "finished":
            self.quiet.pop(task)
            return [{"type": "today", "today": e["today"]}]  # only what it cost
        return []

    def _ask(self, e: dict) -> None:
        number, look = e["id"], ("See the screen", "screen:")
        if e["type"] == "plan":
            parts = "\n".join(f"{i}. {p['title']}" for i, p in enumerate(e.get("parts", []), 1))
            text = f"{e.get('title') or 'The plan'}\n{e['text']}\n\n{parts}\n\nOr write what to change."
            keys = buttons([("Start", f"plan:{number}:yes"), ("Cancel", f"plan:{number}:no")],
                           [("Start, and allow all in this session", f"plan:{number}:all")])
        elif e["type"] == "approval":
            text = f"{'⚠️ Serious step. ' if e.get('serious') else ''}May I do this?\n\n{e['reason']}"
            text += (f"\nIn: {e['app']}" if e.get("app") else "") + (f"\n\n\"{e['text']}\"" if e.get("text") else "")
            keys = buttons([("Allow", f"ok:{number}:yes"), ("Don't allow", f"ok:{number}:no")],
                           [("Always allow this", f"ok:{number}:always")] if e.get("can_always") else [],
                           [("Allow all in this session", f"ok:{number}:all")] if e.get("can_approve_all") else [], [look])
        else:
            text = f"❓ {e['text']}"
            if SECRET.search(e["text"]):
                text += "\n\nDo not send passwords or codes here. Type them on the PC yourself."
            keys = buttons(*[[(o, f"say:{number}:{i}")] for i, o in enumerate(e.get("options", []))], [look])
        self.out.put(("ask", e["task"], text, keys))

    @staticmethod
    def _progress(view: dict) -> str:
        mark = {"paused": "⏸", "needs": "✋", "queued": "⏳"}.get(view["state"], "▶️")
        seconds = int(view["seconds"])
        lines = [f"{mark} {view['title']}  ({seconds // 60}:{seconds % 60:02})"]
        if len(view["parts"]) > 1:
            lines += [f"{'✅' if p['done'] else '▫️'} {p['title']}" for p in view["parts"]]
        now = view.get("now") or view["note"]
        return "\n".join([*lines, *([f"Now: {now}"] if now else [])])

    def _deliver(self, token: str, closing: threading.Event, out: queue.Queue) -> None:
        refresh = 0.0
        with self._client() as client:
            while not closing.is_set():
                try:
                    item = out.get(timeout=0.3)
                except queue.Empty:
                    item = None
                if not (chat := saved().get("chat")):
                    continue
                try:
                    if item:
                        self._send(client, token, chat, item)
                    for task, (when, e) in list(self.later.items()):
                        if time.monotonic() >= when and self.later.pop(task, None):
                            self._ask(e)
                    if time.monotonic() >= refresh:
                        refresh = time.monotonic() + EDIT_EVERY
                        self._refresh(client, token, chat)
                except (Refused, httpx.HTTPError) as error:
                    log.warning("Sending to Telegram failed: %s %s", type(error).__name__, getattr(error, "code", ""))
                    tries = item[-1]["tries"] if item and isinstance(item[-1], dict) and "tries" in item[-1] else 0
                    if item and item[0] != "again" and not closing.is_set() and getattr(error, "code", 0) in (0, 429, 500, 502, 503, 504):
                        out.put(("again", item, {"tries": 1}))
                    elif item and item[0] == "again" and tries < 4 and not closing.is_set():
                        out.put(("again", item[1], {"tries": tries + 1}))
                    closing.wait(min(getattr(error, "wait", 0) or 2, 60))

    def _send(self, client, token, chat, item) -> None:
        kind = item[0]
        if kind == "again":
            return self._send(client, token, chat, item[1])
        if kind == "text":
            for piece in pieces(item[1]):
                self._call(client, token, "sendMessage", chat_id=chat, text=piece, link_preview_options={"is_disabled": True}, **item[2])
        elif kind == "photo":
            self._call(client, token, "sendPhoto", files={"photo": ("screen.png", item[1], "image/png")}, chat_id=str(chat))
        elif kind == "file":
            with open(item[1], "rb") as f:
                self._call(client, token, "sendDocument", files={"document": (Path(item[1]).name, f)}, chat_id=str(chat))
        elif kind == "ask":
            _, task, text, keys = item
            job = self.agent.jobs.get(task)
            if not job or not job.pending:
                return  # answered on the PC meanwhile
            self._close(client, token, chat, task)
            sent = self._call(client, token, "sendMessage", chat_id=chat, text=text[:4000], reply_markup=keys)
            self.asked[task] = {"id": sent["message_id"]}
        elif kind == "closed":
            self._close(client, token, chat, item[1])
        elif kind == "finished":
            _, task, e = item
            self._close(client, token, chat, task)
            shown = self.mine.pop(task, {})
            self.away.discard(task)
            if shown.get("id"):
                self._edit(client, token, chat, shown["id"], self._progress({**shown["view"], "now": "", "note": ""}).replace("▶️", "🏁"))
            mark = {"done": "✅ ", "chat": "", "stopped": "⏹ ", "partial": "⚠️ "}.get(e["outcome"], "❌ ")
            for piece in pieces(mark + (e["text"] or "Done.")):
                self._call(client, token, "sendMessage", chat_id=chat, text=piece, link_preview_options={"is_disabled": True})

    def _close(self, client, token, chat, task: int) -> None:
        """Takes the buttons away from a question that was answered, here or on the PC."""
        if old := self.asked.pop(task, None):
            try:
                self._call(client, token, "editMessageReplyMarkup", chat_id=chat, message_id=old["id"], reply_markup=buttons())
            except Refused:
                pass  # the user deleted the message

    def _edit(self, client, token, chat, message: int, text: str, keys: dict | None = None) -> None:
        try:
            self._call(client, token, "editMessageText", chat_id=chat, message_id=message, text=text[:4000], reply_markup=keys or buttons())
        except Refused as error:
            if error.code == 429:
                raise

    def _refresh(self, client, token, chat) -> None:
        """One message per task that keeps itself up to date, instead of a new message for every step."""
        for task, shown in list(self.mine.items()):
            job = self.agent.jobs.get(task)
            if not job:
                continue
            if not job.list:
                self._call(client, token, "sendChatAction", chat_id=chat, action="typing")
                continue
            if not shown.get("id") and job.pending:
                continue  # the plan itself is on the phone now
            view = job.view()
            text = self._progress(view)
            if re.sub(r"\(\d+:\d\d\)", "", text) == re.sub(r"\(\d+:\d\d\)", "", shown.get("text", "")):
                continue  # only the clock moved on
            paused = view["state"] == "paused"
            keys = buttons([("Continue", f"go:{task}") if paused else ("Pause", f"pause:{task}"), ("Stop", f"stop:{task}"), ("Screen", "screen:")])
            if shown.get("id"):
                self._edit(client, token, chat, shown["id"], text, keys)
            else:
                shown["id"] = self._call(client, token, "sendMessage", chat_id=chat, text=text[:4000], reply_markup=keys,
                                         disable_notification=True)["message_id"]
            shown["text"] = text

    def send_file(self, path: Path) -> None:
        self.out.put(("file", str(path)))
