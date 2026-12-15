"""Garbage collection strategy and weak reference management for PythonJS."""

from __future__ import annotations

import gc
import weakref
from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class GCStats:
    """Runtime garbage collection statistics."""

    tracked_objects: int
    live_objects: int
    collections_triggered: int
    python_gc_counts: tuple[int, int, int]


class GCManager:
    """
    Manages PythonJS object lifecycle and garbage collection.

    PythonJS leverages Python's generational cyclic garbage collector combined with
    weak-reference tracking (`weakref.WeakSet`) for JS objects and `WeakKeyDictionary`
    semantics for `WeakMap` and `WeakSet`. This guarantees cyclic JS closures and
    prototype graphs are reclaimed without memory leaks while preserving weak key
    semantics.
    """

    def __init__(self) -> None:
        self._tracked: weakref.WeakSet[Any] = weakref.WeakSet()
        self.total_allocated: int = 0
        self.collections_triggered: int = 0

    def track(self, obj: Any) -> None:
        try:
            self._tracked.add(obj)
            self.total_allocated += 1
        except TypeError:
            pass

    def collect(self) -> int:
        self.collections_triggered += 1
        return gc.collect()

    def stats(self) -> GCStats:
        return GCStats(
            tracked_objects=self.total_allocated,
            live_objects=len(self._tracked),
            collections_triggered=self.collections_triggered,
            python_gc_counts=gc.get_count(),
        )
