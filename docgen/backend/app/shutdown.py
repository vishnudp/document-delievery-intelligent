"""Tells open live-update streams that the server is stopping.

The server waits for open connections before it stops or reloads, and a browser tab keeps its stream open for ever.
"""
from __future__ import annotations

import signal
import threading

_stopping = threading.Event()


def stopping() -> bool:
    return _stopping.is_set()


def watch() -> None:
    """Note the stop signal, then let the server handle it as before. Called when the app starts."""
    _stopping.clear()
    if threading.current_thread() is not threading.main_thread():
        return   # tests run the app in another thread, where signals do not arrive
    for sig in (signal.SIGTERM, signal.SIGINT):
        before = signal.getsignal(sig)
        if callable(before):
            def handle(number, frame, before=before):
                _stopping.set()
                before(number, frame)
            signal.signal(sig, handle)
