"""Built-in RegExp object backed by Python `re` with JavaScript flags and lastIndex."""

from __future__ import annotations

import re
import time
from typing import Any, List, Optional

import regex as regex_engine

from ..conversions import to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import NULL, UNDEFINED, is_undefined, py_idx_to_utf16_idx, utf16_idx_to_py_idx

REGEX_MATCH_TIMEOUT_SECONDS = 0.25
MAX_REGEX_PATTERN_LENGTH = 10_000


def _js_pattern_to_py(pattern: str) -> str:
    r"""Translate JS-specific regex syntax (named groups `(?<name>...)`, `\k<name>`) to Python regex."""
    out: List[str] = []
    i = 0
    n = len(pattern)
    in_class = False
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            if i + 1 < n and not in_class and pattern[i + 1] == "k" and i + 2 < n and pattern[i + 2] == "<":
                end = pattern.find(">", i + 3)
                if end != -1:
                    name = pattern[i + 3 : end]
                    out.append(f"(?P={name})")
                    i = end + 1
                    continue
            out.append(pattern[i : i + 2])
            i += 2
            continue
        if ch == "[" and not in_class:
            in_class = True
            out.append(ch)
            i += 1
            continue
        if ch == "]" and in_class:
            in_class = False
            out.append(ch)
            i += 1
            continue
        if not in_class and pattern[i : i + 3] == "(?<":
            if i + 3 < n and pattern[i + 3] not in ("=", "!"):
                end = pattern.find(">", i + 3)
                if end != -1:
                    name = pattern[i + 3 : end]
                    out.append(f"(?P<{name}>")
                    i = end + 1
                    continue
        out.append(ch)
        i += 1
    res_pat = "".join(out)
    res_pat = re.sub(r"\\u\{([0-9a-fA-F]+)\}", lambda mm: chr(int(mm.group(1), 16)), res_pat)
    return res_pat


class JSRegExp(JSObject):
    """JavaScript RegExp instance."""

    def __init__(self, pattern: str, flags: str = "", prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        if len(pattern) > MAX_REGEX_PATTERN_LENGTH:
            raise make_js_error("RangeError", "Regular expression pattern is too long")
        self._pattern = pattern
        self._flags = "".join(sorted(set(flags)))
        py_flags = 0
        if "i" in self._flags:
            py_flags |= regex_engine.IGNORECASE
        if "m" in self._flags:
            py_flags |= regex_engine.MULTILINE
        if "s" in self._flags:
            py_flags |= regex_engine.DOTALL
        try:
            self._compiled = regex_engine.compile(_js_pattern_to_py(pattern), py_flags)
        except regex_engine.error as exc:
            raise make_js_error("SyntaxError", f"Invalid regular expression /{pattern}/{flags}: {exc}")

        self.define_own_property_value("source", pattern or "(?:)", writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("flags", self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("global", "g" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("ignoreCase", "i" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("multiline", "m" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("dotAll", "s" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("sticky", "y" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("unicode", "u" in self._flags, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("lastIndex", 0.0, writable=True, enumerable=False, configurable=False)

    def _run(self, operation: str, *args: Any, interpreter: Any = None, **kwargs: Any) -> Any:
        try:
            method = getattr(self._compiled, operation)
            return method(*args, timeout=REGEX_MATCH_TIMEOUT_SECONDS, **kwargs)
        except TimeoutError as exc:
            raise make_js_error("RangeError", "Regular expression matching timed out", interpreter) from exc

    def iter_matches(self, s: str, interpreter: Any) -> Any:
        deadline = time.monotonic() + REGEX_MATCH_TIMEOUT_SECONDS
        try:
            for match in self._compiled.finditer(s, timeout=REGEX_MATCH_TIMEOUT_SECONDS):
                if time.monotonic() >= deadline:
                    raise TimeoutError
                yield match
        except TimeoutError as exc:
            raise make_js_error("RangeError", "Regular expression matching timed out", interpreter) from exc

    def exec_str(self, s: str, interp: Any) -> Any:
        is_global = "g" in self._flags or "y" in self._flags
        last_u16 = int(to_number(self.get("lastIndex", interp), interp)) if is_global else 0
        if last_u16 < 0:
            last_u16 = 0
        py_last = utf16_idx_to_py_idx(s, last_u16)
        if last_u16 > py_idx_to_utf16_idx(s, len(s)):
            if is_global:
                self.set("lastIndex", 0.0, interp)
            return NULL

        if "y" in self._flags:
            m = self._run("match", s, py_last, interpreter=interp)
        else:
            m = self._run("search", s, py_last, interpreter=interp)

        if m is None:
            if is_global:
                self.set("lastIndex", 0.0, interp)
            return NULL

        if is_global:
            self.set("lastIndex", float(py_idx_to_utf16_idx(s, m.end())), interp)

        groups = [m.group(0)] + [g if g is not None else UNDEFINED for g in m.groups()]
        arr = JSArray(groups, prototype=interp.array_prototype if interp else None)
        arr.define_own_property_value("index", float(py_idx_to_utf16_idx(s, m.start())))
        arr.define_own_property_value("input", s)
        if self._compiled.groupindex:
            groups_obj = JSObject(prototype=NULL)
            for k, v in m.groupdict().items():
                groups_obj.define_own_property_value(k, v if v is not None else UNDEFINED)
            arr.define_own_property_value("groups", groups_obj)
        else:
            arr.define_own_property_value("groups", UNDEFINED)
        return arr


def install_regexp_builtins(interp: Any) -> None:
    fn_proto = interp.function_prototype
    re_proto = interp.regexp_prototype

    def _req_re(t: Any, i: Any) -> JSRegExp:
        if isinstance(t, JSRegExp):
            return t
        raise make_js_error("TypeError", "Method RegExp.prototype called on incompatible receiver", i)

    re_proto.define_own_property_value(
        "exec",
        JSNativeFunction("exec", lambda t, a, i: _req_re(t, i).exec_str(to_string(a[0] if a else UNDEFINED, i), i), 1, fn_proto),
        enumerable=False,
    )
    re_proto.define_own_property_value(
        "test",
        JSNativeFunction("test", lambda t, a, i: _req_re(t, i).exec_str(to_string(a[0] if a else UNDEFINED, i), i) is not NULL, 1, fn_proto),
        enumerable=False,
    )
    re_proto.define_own_property_value(
        "toString",
        JSNativeFunction("toString", lambda t, a, i: f"/{_req_re(t, i)._pattern}/{_req_re(t, i)._flags}", 0, fn_proto),
        enumerable=False,
    )

    def re_construct(a: List[Any], i: Any, nt: Any) -> JSRegExp:
        pat = "" if not a or is_undefined(a[0]) else (a[0]._pattern if isinstance(a[0], JSRegExp) else to_string(a[0], i))
        flags = "" if len(a) < 2 or is_undefined(a[1]) else to_string(a[1], i)
        return JSRegExp(pat, flags, prototype=re_proto)

    re_ctor = JSNativeFunction(
        "RegExp",
        lambda t, a, i: a[0] if a and isinstance(a[0], JSRegExp) and len(a) < 2 else re_construct(a, i, None),
        2,
        fn_proto,
        is_constructor=True,
        construct_fn=re_construct,
    )
    re_ctor.define_own_property_value("prototype", re_proto, writable=False, enumerable=False, configurable=False)
    re_proto.define_own_property_value("constructor", re_ctor, enumerable=False)
    interp.global_object.define_own_property_value("RegExp", re_ctor, enumerable=False)
