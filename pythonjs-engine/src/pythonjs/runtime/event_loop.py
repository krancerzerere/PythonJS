"""Event loop, microtask queue, and timer/macrotask scheduling for PythonJS."""

from __future__ import annotations

import heapq
import time
from collections import deque
from contextlib import AbstractContextManager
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

    def __init__(self, execution_scope: Optional[Callable[[], AbstractContextManager[Any]]] = None) -> None:
        self.microtasks: Deque[Callable[[], None]] = deque()
        self.timers: List[TimerTask] = []
        self._timer_map: Dict[int, TimerTask] = {}
        self._next_timer_id = 1
        self._seq = 0
        self._execution_scope = execution_scope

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
        if self._execution_scope is not None:
            with self._execution_scope():
                self._drain_microtasks()
            return
        self._drain_microtasks()

    def _drain_microtasks(self) -> None:
        while self.microtasks:
            task = self.microtasks.popleft()
            task()

    def run_until_empty(self, max_wait_s: float = 5.0) -> None:
        """Drain queued work until idle or the maximum wait time is reached."""
        if self._execution_scope is not None:
            with self._execution_scope():
                self._run_until_empty(max_wait_s)
            return
        self._run_until_empty(max_wait_s)

    def _run_until_empty(self, max_wait_s: float) -> None:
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
            elapsed = now - start
            if elapsed >= max_wait_s:
                break
            if next_timer.fire_at > now:
                remaining = next_timer.fire_at - now
                if remaining > max_wait_s - elapsed:
                    break
                time.sleep(remaining)
            task = heapq.heappop(self.timers)
            if not task.cancelled:
                self._timer_map.pop(task.timer_id, None)
                task.callback()
                self.drain_microtasks()
