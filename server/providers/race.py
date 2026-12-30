"""Asks the AI again when an answer is stuck, and takes whichever answer comes first.

The same request can take two seconds or more than a minute, depending on the provider's queue. Asking twice is safe:
nothing happens on the computer until one answer is chosen."""
import queue
import threading
import time

ASK_AGAIN = (20, 15)  # seconds without an answer before the second and the third request


def first(ask, busy, late=lambda answer: None, stopped=lambda: False):
    """`ask()` makes one request. Returns (answer, how many requests were made). `late` gets the answers nobody needs."""
    answers, lock, chosen = queue.Queue(), threading.Lock(), []

    def one(number):
        try:
            answer, error = ask(), None
        except Exception as problem:
            answer, error = None, problem
        with lock:
            if not chosen:
                if error is None:
                    chosen.append(number)
                return answers.put((answer, error))
        if error is None:
            late(answer)

    asked = open_ = 0
    waits = (*ASK_AGAIN, None)
    while True:
        if asked < len(waits):
            threading.Thread(target=one, args=(asked,), daemon=True).start()
            wait, asked, open_ = waits[asked], asked + 1, open_ + 1
            until = time.monotonic() + wait if wait else None
        while True:
            try:
                answer, error = answers.get(timeout=None if until is None else max(until - time.monotonic(), 0))
            except queue.Empty:
                if stopped():
                    until = None  # the user stopped, so no more requests
                    continue
                break  # stuck: ask once more
            if error is None:
                return answer, asked
            open_ -= 1
            if busy(error) and asked < len(waits) and not stopped():
                break
            if open_ and (busy(error) or getattr(error, "status_code", None) == 429):
                continue  # another request is still on its way
            with lock:
                chosen.append(-1)
            raise error
