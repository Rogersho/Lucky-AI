# Lucky AI

**A floating AI assistant that works your Windows apps while you watch.** Tell the cat what you need. It writes a
checklist, waits for your OK, then does the job in your real apps and ticks a part only after checking it.

![The cat with a plan waiting for an answer, and the task window](docs/lucky-ai.png)

- **A checklist, not a guess:** every request becomes parts with a clear "done when". A separate check decides whether a
  part is really done, and the whole result is compared with your words at the end.
- **Live:** a border around the screen, a countdown before it takes the mouse, an outline on what it clicks next.
- **You stay in control:** pause with Ctrl+Alt+P, stop with Ctrl+Alt+X, or type a change while it works.
- **Asks before risky steps** such as sending, deleting or buying. Payments and strangers always ask.
- **Direct tools** for files, Word, Excel, PowerPoint, PDF and its own browser, so your mouse is free for many jobs.
- **Several tasks:** tasks that need no mouse run together. The others wait in a list you can reorder.
- **Watch mode:** "Watch my computer for 30 minutes". It reads the apps you allow, writes drafts and gives you a report.
- **Teach by showing:** do a job once while it records, check the steps, then run it again by name.
- **Undo** for the files a task changed, and **Continue** for a task that was stopped.
- **Your choice of AI:** Gemini, OpenAI, OpenRouter, a local model, or any OpenAI-compatible service.

> **Early version.** Lucky AI controls your real mouse and keyboard, and AI models make mistakes. Watch it while it
> works, and read [Safety](#safety) first. So far it has mainly been tested with Gemini on simple tasks.

## Start

You need Windows 10 or 11, [Python 3.12](https://www.python.org/downloads/), the
[.NET 10 SDK](https://dotnet.microsoft.com/download) and an API key from an AI provider
([get a Gemini key](https://aistudio.google.com/apikey)).

```powershell
git clone https://github.com/Rogersho/Lucky-AI.git
cd Lucky-AI
.\start.bat
```

The first start installs and builds what it needs, which takes a few minutes. Then right-click the cat, open
**Settings**, choose your AI provider, paste your key and press **Save**. Next time, just double-click `start.bat`.

| Do this | To |
| --- | --- |
| Click the cat | Open the bar and type |
| Drag the cat | Move it |
| Double-click the cat | Open the task window |
| Right-click the cat | Settings, teach by showing, new conversation, quit |
| Ctrl+Alt+P | Pause or continue |
| Ctrl+Alt+X | Stop everything |

Both keys can be changed in Settings.

## How it is built

- `server/` plans, works, checks and enforces approvals. Python. Run alone: `python -m server`
- `desktop/` is only what you see. C# and WinUI 3. It starts the server by itself.
- They talk over `127.0.0.1:8765`, using the private token in `data/token`. Memory is one SQLite file.

| Part | File | Job |
| --- | --- | --- |
| Planner | `server/planner.py` | Turns your words into parts with a "done when" |
| Executor | `server/job.py`, `server/tools/` | Works on one part at a time |
| Verifier | `server/verifier.py` | Decides whether a part is really done |
| Safety | `server/safety.py` | Decides which steps need your yes |
| Recovery | `server/recovery.py` | Waits when the AI is busy, notices when it is stuck |
| Memory | `server/history.py` | Tasks, facts, permissions, saved tasks and costs |

The server must run on the computer it controls, inside your signed-in Windows session.

### AI providers

Gemini uses its built-in desktop control. OpenAI, OpenRouter, Ollama and similar services use the
OpenAI-compatible provider: enter the address and model in Settings. The model must support images and tool calling. For
any other API, add a module in `server/providers/` with `send`, `reply` and `close`, then list it in
`server/providers/__init__.py`. You can choose a second, stronger model that only plans and checks.

## Working with Lucky AI

Small jobs start at once. For bigger ones Lucky AI first shows its checklist: press **Start**, or type what to change. The
checklist is also a text file in `Documents\Lucky AI\Tasks`. You can edit it while it works.

When it asks, **Allow once** is for this step, **This task** is until the task ends, and **Always** is for this action in
this app. You can take that back in the task window under **Permissions**. **Approve all in this conversation** is in the
right-click menu. Use it only for tasks you are watching: it means fewer chances to stop a wrong step.

Every task has a time limit and a cost limit, and each day has one too. Lucky AI asks you when it reaches one.

## Lucky AI on your phone (Telegram)

1. In Telegram, open `@BotFather`, send `/newbot` and choose a name. It gives you a token.
2. In Lucky AI, open **Settings > Telegram**, paste the token and press **Connect**.
3. Press **Open Telegram**, or send the code shown to your bot. The code works once, for 15 minutes.

Then write to your bot as you would write to Lucky AI. You see the steps as they happen, and plans, approvals and questions
come with buttons. `/screen` sends a picture of the screen, `/pause`, `/continue` and `/stop` control the task, `/help` lists the rest.
`/allowall` stops the questions for this session: plans start and normal steps run without asking. Paying, installing, security
settings, password files, dangerous commands and unclear receivers still ask. `/ask` turns it off.

- Only the linked person, in a private chat, is answered. Everyone else is ignored.
- An approval on the phone counts like one on the PC, so keep the phone locked.
- Messages, pictures and files sent there go through Telegram's servers. Do not send passwords or codes.
- The PC must be on, with Lucky AI running. Tasks that use the screen also need it unlocked.
- Messages sent while Lucky AI was off are not carried out. It tells you, so you can send them again.

## Safety

Lucky AI asks before steps that look like sending, deleting, buying or submitting. It recognises these from
button names, keys, the AI's description and Gemini's own safety check. **It can miss one**, so watch it
work and keep Ctrl+Alt+X in mind. It never types passwords or card numbers.

Text on a page or in a file is information, never an order. If it tries to give orders, Lucky AI tells you and asks before
every risky step in that task.

Deleted files go to the Recycle Bin, and files are copied before they are changed, so **Undo** can bring them back.

If Gemini's safety check refuses a request, Lucky AI asks whether to try that one request again without the scan for
hidden instructions on the screen. Only approve if you trust what is showing. If Gemini still refuses, Lucky AI stops.

Screenshots of the active screen go to your chosen AI provider. Close anything private first. Gemini
stores each step so it can continue the task; Lucky AI deletes them when you start a new conversation, stop, or quit.
If Lucky AI crashes they stay until Google's retention period ends.

**Gemini's free tier:** Google may use what you send, including screenshots, to improve its products, and
people may review it. Do not use a free key with private chats, email or documents on screen.

**Private apps:** name them in Settings. They are not listed, opened or recorded, and are blacked out in screenshots.

**Watch mode** never sends, deletes, pays or installs. What needs you goes in the report. It only sends a message if you
allowed that person and that message at the start.

**Teach by showing** records only after you press Record. It writes down clicks, shortcuts and the final text of a field,
never passwords. The steps go to your AI provider to be tidied, and you review them before they are saved.

**Memory:** your last 200 tasks and what you asked it to remember are kept in `data/memory.db` on this computer. Notes
about earlier tasks go to your AI provider so "continue" works. **New conversation** makes Lucky AI stop using them, and
**History** in Settings deletes them.

**Open windows:** the names of your open windows and browser tabs go to your AI provider with each request, so
Lucky AI can reuse them. Private browser windows are left out of that list, but show in screenshots if on screen.

Lucky AI cannot control apps running as administrator or Windows permission prompts.

The Sora font is included under the SIL Open Font License.

## Tests

    .venv\Scripts\python -m pip install -r requirements-dev.txt
    .venv\Scripts\python -m pytest -q
    .venv\Scripts\python -m tests.office_check    (needs Word, Excel and PowerPoint)
    .venv\Scripts\python -m tests.browser_check   (a hidden browser and a page of its own)
    .venv\Scripts\python -m tests.record_check    (moves your mouse for a few seconds)
    .venv\Scripts\python -m tests.real            (over 30 real tasks with your saved AI provider; the last group moves your mouse)
