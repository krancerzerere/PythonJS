"""Event loop, microtask queue, and timer/macrotask scheduling for PythonJS."""

from __future__ import annotations

import heapq
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple


@dataclass(order=True)
class TimerTask:
    fire_at: float
    seq: int
    timer_id: int = field(compare=False)
    callback: Callable[[], None] = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


class EventLoop:
    """ECMAScript-compliant event loop with microtask checkpoint draining."""

    def __init__(self) -> None:
        self.microtasks: Deque[Callable[[], None]] = deque()
        self.timers: List[TimerTask] = []
        self._timer_map: Dict[int, TimerTask] = {}
        self._next_timer_id = 1
        self._seq = 0

    def enqueue_microtask(self, fn: Callable[[], None]) -> None:
        self.microtasks.append(fn)

    def set_timeout(self, callback: Callable[[], None], delay_ms: float = 0.0) -> int:
        delay_s = max(0.0, float(delay_ms) / 1000.0)
        timer_id = self._next_timer_id
        self._next_timer_id += 1
        self._seq += 1
        task = TimerTask(
            fire_at=time.monotonic() + delay_s,
            seq=self._seq,
            timer_id=timer_id,
            callback=callback,
        )
        self._timer_map[timer_id] = task
        heapq.heappush(self.timers, task)
        return timer_id

    def clear_timeout(self, timer_id: int) -> None:
        task = self._timer_map.pop(timer_id, None)
        if task is not None:
            task.cancelled = True

    def drain_microtasks(self) -> None:
        """Run all queued microtasks (including those enqueued during execution)."""
        while self.microtasks:
            task = self.microtasks.popleft()
            task()

    def run_until_empty(self, max_wait_s: float = 5.0) -> None:
        """Drain all microtasks and pending timers until the event loop is idle."""
        start = time.monotonic()
        while True:
            self.drain_microtasks()
            # Discard cancelled timers at head
            while self.timers and self.timers[0].cancelled:
                heapq.heappop(self.timers)
            if not self.timers:
                break
            next_timer = self.timers[0]
            now = time.monotonic()
            if next_timer.fire_at > now:
                remaining = next_timer.fire_at - now
                if (now - start) + remaining > max_wait_s:
                    # Cap sleep to avoid hanging tests on long timers
                    time.sleep(min(remaining, 0.05))
                else:
                    time.sleep(remaining)
            task = heapq.heappop(self.timers)
            if not task.cancelled:
                self._timer_map.pop(task.timer_id, None)
                task.callback()
                self.drain_microtasks()
