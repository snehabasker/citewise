"""One long-lived event loop (in a daemon thread) for the async agent frameworks.

Why: `asyncio.run` per question creates and closes a loop each time, but the shared
AsyncAzureOpenAI client keeps pooled connections bound to the loop that opened them. The
next question that reuses one fails with "Event loop is closed". On the first live dev run
this turned every second Agent Framework question into a refusal (accuracy 0.60, all
misses `model_error`). Running every coroutine on the same loop fixes it, and it is safe
to call from FastAPI's thread pool.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")

_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None


def _get_loop() -> asyncio.AbstractEventLoop:
    global _loop
    with _lock:
        if _loop is None or _loop.is_closed():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="citewise-agent-loop",
                             daemon=True).start()
            _loop = loop
        return _loop


def run(coro: Coroutine[Any, Any, T], timeout: float = 120.0) -> T:
    """Run `coro` on the shared loop and wait for its result (from any non-loop thread)."""
    return asyncio.run_coroutine_threadsafe(coro, _get_loop()).result(timeout)
