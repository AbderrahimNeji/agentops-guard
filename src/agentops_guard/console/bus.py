"""In-process publish/subscribe used to push live events to browsers (Server-Sent Events).

Publishers are worker threads; subscribers are asyncio queues owned by the API's event loop.
"""
import asyncio
import json
import threading
import time
from collections import deque


class EventBus:
    def __init__(self, history: int = 300):
        self._subs: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self.recent: deque = deque(maxlen=history)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subs.add((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs = {s for s in self._subs if s[1] is not q}

    def publish(self, type_: str, **data) -> None:
        event = {"type": type_, "ts": time.time(), **data}
        payload = json.dumps(event, default=str)
        self.recent.append(event)
        with self._lock:
            subs = list(self._subs)
        for loop, q in subs:
            def put(q=q):
                if not q.full():          # a slow client loses events rather than blocking agents
                    q.put_nowait(payload)
            try:
                loop.call_soon_threadsafe(put)
            except RuntimeError:          # loop closed
                self.unsubscribe(q)


bus = EventBus()
