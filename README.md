# Lucky AI

**A floating AI assistant that works your Windows apps while you watch.** Tell it what you need in a chat. It
writes a plan, waits for your OK, then moves the mouse, clicks and types in your real apps.

![The floating button, a plan waiting for an answer, and an approval before sending](docs/lucky-ai.png)

- **Talks first:** nothing is clicked or typed until you agree to the plan.
- **Live:** you see every step, with a ring around the mouse that pulses on each click.
- **Asks before risky steps** such as sending, deleting or buying.
- **Remembers:** say "continue" after a failure and it picks up where it stopped.
- **Reuses** the windows and browser tabs you already have open.
- **Your choice of AI:** Gemini, OpenAI, OpenRouter, a local model, or any OpenAI-compatible service.

> **Early version.** Lucky AI controls your real mouse and keyboard, and AI models make mistakes. Watch it while it
> works, and read [Safety](#safety) first. So far it has mainly been tested with Gemini on simple tasks.

## Start

You need Windows 10 or 11, [Python 3.12](https://www.python.org/downloads/) and an API key from an AI provider
([get a Gemini key](https://aistudio.google.com/apikey)).

```powershell
git clone https://github.com/Rogersho/Lucky-AI.git
cd Lucky-AI
.\start.bat
```

The first start installs what it needs. Then click the round button, open **Settings**, choose your AI provider,
paste your key and press **Save and test**. Next time, just double-click `start.bat`.

Drag the button to move it. Right-click it to start a new conversation or quit.

| Key | Does |
| --- | --- |
| Ctrl+Alt+Space | Open or collapse the panel |
| Ctrl+Alt+X | Stop immediately |

## How it is built

- `server/` controls the computer, talks to the AI and enforces approvals. Run alone: `python -m server`
- `ui/` is only the floating button and panel. Run alone: `python -m ui`
- They talk over `127.0.0.1:8765`, using the private token in `data/token`.

The server must run on the computer it controls, inside your signed-in Windows session.

### AI providers

Gemini uses its built-in desktop control. OpenAI, OpenRouter, Ollama and similar services use the
OpenAI-compatible provider: press **Add** in Settings and enter the address and model. The model must
support images and tool calling. For any other API, add a module in `server/providers/` with `send`,
`reply` and `close`, then list it in `server/providers/__init__.py`.

## Talking with Lucky AI

The panel is a chat. For a task, Lucky AI first writes its plan. Press **Do it**, answer "yes", or write back to
change it. The server blocks all clicking and typing until you agree. Enter sends, Shift+Enter adds a line.

**Approve all in this chat** stops the questions until you start a new conversation, turn it off at the top of the
panel, or close Lucky AI. Plans and approved steps are still listed in the chat. Lucky AI still asks when Gemini itself
requires a confirmation, such as for payments, and when Gemini's safety check blocks a request. Use it only for
tasks you are watching: nothing else stops a wrong message or deletion.

## Safety

Lucky AI asks before steps that look like sending, deleting, buying or submitting. It recognises these from
button names, keys, the AI's description and Gemini's own safety check. **It can miss one**, so watch it
work and keep Ctrl+Alt+X in mind. It refuses to type into password fields Windows identifies.

If Gemini's safety check refuses a request, Lucky AI asks whether to try that one request again without the scan for
hidden instructions on the screen. Only approve if you trust what is showing. If Gemini still refuses, Lucky AI stops.

Screenshots of the active screen go to your chosen AI provider. Close anything private first. Gemini
stores each step so it can continue the task; Lucky AI deletes them when you start a new conversation, stop, or quit.
If Lucky AI crashes they stay until Google's retention period ends.

**Gemini's free tier:** Google may use what you send, including screenshots, to improve its products, and
people may review it. Do not use a free key with private chats, email or documents on screen.

**Memory:** your last 50 tasks and their steps are kept in `data/memory.db` on this computer. When a new
conversation starts, or after a failure, the last 6 go to your AI provider so "continue" works. **New
conversation** makes Lucky AI stop using them, and **Clear history** deletes them.

**Open windows:** the names of your open windows and browser tabs go to your AI provider with each request, so
Lucky AI can reuse them. Private browser windows are left out of that list, but show in screenshots if on screen.

Lucky AI cannot control apps running as administrator or Windows permission prompts.

## New desktop UI (early test)

`desktop/` holds the start of a new C# and WinUI 3 interface. For now it only shows the floating cat and the ask
bar, and is not connected to the server. To try it, install the .NET 10 SDK, run `dotnet build -c Release` in
`desktop`, then open `desktop/try-cat.bat`. The Sora font is included under the SIL Open Font License.

## Tests

    .venv\Scripts\python -m pytest -q
    .venv\Scripts\python -m tests.ai_check      (one real task with your saved AI provider)
    .venv\Scripts\python -m tests.live_check    (moves your mouse; uses Calculator and a test window)
