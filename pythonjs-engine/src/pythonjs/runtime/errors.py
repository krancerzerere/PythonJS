"""JavaScript error types and runtime exception wrappers."""

from __future__ import annotations

from typing import Any, List, Optional

from ..lexer.tokens import SourceLocation


class JSErrorException(Exception):
    """Python exception carrying a thrown JavaScript value and call stack."""

    def __init__(
        self,
        js_value: Any,
        location: Optional[SourceLocation] = None,
        stack_frames: Optional[List[str]] = None,
    ) -> None:
        self.js_value = js_value
        self.location = location
        self.stack_frames: List[str] = list(stack_frames or [])
        super().__init__(self.format_error())

    def format_error(self) -> str:
        from .conversions import to_string
        from .objects import JSObject

        if isinstance(self.js_value, JSObject):
            name = to_string(self.js_value.get("name"))
            msg = to_string(self.js_value.get("message"))
            header = f"{name}: {msg}" if msg else name
        else:
            header = f"Uncaught {to_string(self.js_value)}"
        if self.location:
            header += f"\n    at {self.location}"
        if self.stack_frames:
            header += "\n" + "\n".join(f"    at {f}" for f in self.stack_frames)
        return header


# Control-flow signals implemented as internal exceptions for clean unwinding
class _ControlSignal(Exception):
    pass


class ExecutionLimitExceeded(RuntimeError):
    """Raised outside JavaScript semantics when an execution budget is exhausted."""


class ReturnSignal(_ControlSignal):
    def __init__(self, value: Any) -> None:
        self.value = value


class BreakSignal(_ControlSignal):
    def __init__(self, label: Optional[str] = None) -> None:
        self.label = label


class ContinueSignal(_ControlSignal):
    def __init__(self, label: Optional[str] = None) -> None:
        self.label = label


class YieldSignal(_ControlSignal):
    def __init__(self, value: Any, delegate: bool = False) -> None:
        self.value = value
        self.delegate = delegate


def make_js_error(
    error_name: str,
    message: str,
    interpreter: Optional[Any] = None,
    location: Optional[SourceLocation] = None,
) -> JSErrorException:
    """Construct a JS Error object (TypeError, ReferenceError, etc.) wrapped in JSErrorException."""
    from .objects import JSObject

    proto = None
    if interpreter is not None and error_name in interpreter.error_prototypes:
        proto = interpreter.error_prototypes[error_name]
    elif interpreter is not None and "Error" in interpreter.error_prototypes:
        proto = interpreter.error_prototypes["Error"]

    err_obj = JSObject(prototype=proto)
    err_obj.define_own_property_value("name", error_name, writable=True, enumerable=False, configurable=True)
    err_obj.define_own_property_value("message", message, writable=True, enumerable=False, configurable=True)
    frames = list(interpreter.call_stack) if interpreter is not None else []
    stack_str = f"{error_name}: {message}"
    if location:
        stack_str += f"\n    at {location}"
    for f in reversed(frames):
        stack_str += f"\n    at {f}"
    err_obj.define_own_property_value("stack", stack_str, writable=True, enumerable=False, configurable=True)
    return JSErrorException(err_obj, location=location, stack_frames=list(reversed(frames)))
