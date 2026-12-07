"""Server-sent events: tell the browser when the spec or the sketches file changed."""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator

HEARTBEAT_SECONDS = 15


def sse_stream(read_versions: Callable[[], dict], on_change: Callable[[str], dict] | None = None,
               poll: float = 0.5, sleep: Callable[[float], None] = time.sleep,
               stop: Callable[[], bool] = lambda: False) -> Iterator[str]:
    """Yield SSE text whenever a value in `read_versions()` (name -> version) changes.

    `on_change(name)` may return extra data that is sent with the event (for example the change summary).
    A comment line is sent now and then so proxies and browsers keep the connection open."""
    last = read_versions()
    yield "retry: 1000\n\n"
    quiet = 0.0
    while not stop():
        sleep(poll)
        quiet += poll
        current = read_versions()
        for name, version in current.items():
            if version != last.get(name):
                data = {"version": version, **(on_change(name) if on_change else {})}
                yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
                quiet = 0.0
        last = current
        if quiet >= HEARTBEAT_SECONDS:
            yield ": keep-alive\n\n"
            quiet = 0.0
