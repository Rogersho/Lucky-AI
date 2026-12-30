import logging
import threading
from logging.handlers import RotatingFileHandler

import uvicorn

from . import config, hotkey
from .app import create_app
from .tools.browser import BROWSER
from .win.screen import enable_dpi_awareness


def main() -> None:
    enable_dpi_awareness()
    config.token()
    handler = RotatingFileHandler(config.DATA / "server.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpcore", "google_genai", "openai", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    def close():
        server.should_exit = True
    def on_agent(name):
        def call():
            agent = getattr(app.state, "agent", None)
            if agent:
                getattr(agent, name)()
        return call

    def set_keys():
        keys = config.settings()
        hotkey.listen({keys["key_stop"]: on_agent("stop"), keys["key_pause"]: on_agent("toggle_pause")})
    app = create_app(on_shutdown=close, on_keys=set_keys)
    server = uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT,
                                           log_config=None, access_log=False))

    set_keys()
    threading.Thread(target=BROWSER.find, daemon=True).start()  # it may still be open from before
    config.get_key("gemini")  # loads the credential store now, so Settings opens quickly
    server.run()


if __name__ == "__main__":
    main()
