"""Global built-ins, Function.prototype, console, timers, and URI/number helpers."""

from __future__ import annotations

import math
import re
import time
import urllib.parse
from typing import Any, Dict, List

from ..conversions import is_callable, number_to_string, to_boolean, to_number, to_string
from ..errors import make_js_error
from ..functions import JSBoundFunction, JSCallable, JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import (
    NULL,
    UNDEFINED,
    JSBigInt,
    JSSymbol,
    is_bigint,
    is_bool,
    is_null,
    is_number,
    is_string,
    is_symbol,
    is_undefined,
)


def format_js_value(val: Any, interp: Any, depth: int = 0) -> str:
    """Format a JS value for console.log output."""
    if is_undefined(val):
        return "undefined"
    if is_null(val):
        return "null"
    if is_bool(val):
        return "true" if val else "false"
    if is_number(val):
        return number_to_string(float(val))
    if is_string(val):
        return val if depth == 0 else repr(val)
    if is_bigint(val):
        return f"{val.value}n"
    if is_symbol(val):
        return repr(val)
    if is_callable(val):
        name = getattr(val, "name", "") or "anonymous"
        return f"[Function: {name}]"
    if isinstance(val, JSArray):
        if depth > 2:
            return "[Array]"
        return "[ " + ", ".join(format_js_value(el, interp, depth + 1) for el in val._elements) + " ]" if val._elements else "[]"
    if isinstance(val, JSObject):
        if depth > 2:
            return "[Object]"
        from .collections import JSMap, JSSet
        from .date_builtin import JSDate
        from .promise_builtin import JSPromise
        from .regexp_builtin import JSRegExp

        if isinstance(val, JSDate):
            return "Invalid Date" if math.isnan(val.timestamp_ms) else val.get("toISOString", interp).call(val, [], interp)
        if isinstance(val, JSRegExp):
            return f"/{val._pattern}/{val._flags}"
        if isinstance(val, JSMap):
            items = ", ".join(f"{format_js_value(k, interp, depth + 1)} => {format_js_value(v, interp, depth + 1)}" for k, v in val._entries)
            return f"Map({len(val._entries)}) {{ {items} }}" if items else "Map(0) {}"
        if isinstance(val, JSSet):
            items = ", ".join(format_js_value(v, interp, depth + 1) for v in val._items)
            return f"Set({len(val._items)}) {{ {items} }}" if items else "Set(0) {}"
        if isinstance(val, JSPromise):
            return f"Promise {{ <{val.state}> }}"
        keys = val.own_keys(include_symbols=False, enumerable_only=True)
        if not keys:
            return "{}"
        pairs = [f"{k}: {format_js_value(val.get(k, interp), interp, depth + 1)}" for k in keys]
        return "{ " + ", ".join(pairs) + " }"
    return str(val)


def _js_parse_int(t: Any, a: List[Any], i: Any) -> float:
    s = to_string(a[0] if a else UNDEFINED, i).strip()
    radix = int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else 0
    if radix != 0 and (radix < 2 or radix > 36):
        return float("nan")
    sign = 1
    if s.startswith("-"):
        sign = -1
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if radix == 0:
        if s.lower().startswith("0x"):
            radix = 16
            s = s[2:]
        else:
            radix = 10
    elif radix == 16 and s.lower().startswith("0x"):
        s = s[2:]
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"[:radix]
    buf = []
    for ch in s.lower():
        if ch in digits:
            buf.append(ch)
        else:
            break
    if not buf:
        return float("nan")
    return float(sign * int("".join(buf), radix))


def _js_parse_float(t: Any, a: List[Any], i: Any) -> float:
    s = to_string(a[0] if a else UNDEFINED, i).lstrip()
    if s.startswith("Infinity") or s.startswith("+Infinity"):
        return float("inf")
    if s.startswith("-Infinity"):
        return float("-inf")
    m = re.match(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", s)
    if not m:
        return float("nan")
    return float(m.group(0))


def install_global_builtins(interp: Any) -> None:
    g = interp.global_object
    fn_proto = interp.function_prototype

    # Function.prototype
    def fn_call(t: Any, a: List[Any], i: Any) -> Any:
        if not is_callable(t):
            raise make_js_error("TypeError", "Function.prototype.call called on non-callable", i)
        this_arg = a[0] if a else UNDEFINED
        return t.call(this_arg, a[1:], i)

    def fn_apply(t: Any, a: List[Any], i: Any) -> Any:
        if not is_callable(t):
            raise make_js_error("TypeError", "Function.prototype.apply called on non-callable", i)
        this_arg = a[0] if a else UNDEFINED
        arg_arr = a[1] if len(a) > 1 else UNDEFINED
        if is_undefined(arg_arr) or is_null(arg_arr):
            call_args: List[Any] = []
        elif isinstance(arg_arr, JSArray):
            call_args = list(arg_arr._elements)
        else:
            call_args = i.iterate(arg_arr)
        return t.call(this_arg, call_args, i)

    def fn_bind(t: Any, a: List[Any], i: Any) -> JSBoundFunction:
        if not is_callable(t):
            raise make_js_error("TypeError", "Function.prototype.bind called on non-callable", i)
        this_arg = a[0] if a else UNDEFINED
        return JSBoundFunction(t, this_arg, a[1:], prototype=fn_proto)

    fn_proto.define_own_property_value("call", JSNativeFunction("call", fn_call, 1, fn_proto), enumerable=False)
    fn_proto.define_own_property_value("apply", JSNativeFunction("apply", fn_apply, 2, fn_proto), enumerable=False)
    fn_proto.define_own_property_value("bind", JSNativeFunction("bind", fn_bind, 1, fn_proto), enumerable=False)
    fn_proto.define_own_property_value("toString", JSNativeFunction("toString", lambda t, a, i: f"function {getattr(t, 'name', '')}() {{ [native/js code] }}", 0, fn_proto), enumerable=False)

    def dynamic_function_ctor(t: Any, a: List[Any], i: Any) -> Any:
        from ...lexer import Lexer, LexerError
        from ...parser import ParseError, Parser, ast_nodes as ast
        from ...analyzer import SemanticAnalyzer, SemanticError
        from ..functions import JSFunction

        if not a:
            params_src = ""
            body_src = ""
        else:
            params_src = ",".join(to_string(p, i) for p in a[:-1])
            body_src = to_string(a[-1], i)
        src_code = f"function anonymous({params_src}) {{\n{body_src}\n}}"
        try:
            tokens = Lexer(src_code, "<Function>").tokenize()
            program = Parser(tokens, source_type="script").parse()
            SemanticAnalyzer().analyze(program)
        except (LexerError, ParseError, SemanticError) as exc:
            raise make_js_error("SyntaxError", str(exc), i)
        if not program.body or not isinstance(program.body[0], ast.FunctionDeclaration):
            raise make_js_error("SyntaxError", "Invalid Function() syntax", i)
        fn_decl = program.body[0]
        return JSFunction(
            name="anonymous",
            params=fn_decl.params,
            body=fn_decl.body,
            closure_env=i.global_env,
            interpreter=i,
            is_async=fn_decl.is_async,
            is_generator=fn_decl.is_generator,
        )

    fn_ctor = JSNativeFunction("Function", dynamic_function_ctor, 1, fn_proto, is_constructor=True)
    fn_ctor.define_own_property_value("prototype", fn_proto, writable=False, enumerable=False, configurable=False)
    fn_proto.define_own_property_value("constructor", fn_ctor, enumerable=False)
    g.define_own_property_value("Function", fn_ctor, enumerable=False)

    # Global constants
    g.define_own_property_value("undefined", UNDEFINED, writable=False, enumerable=False, configurable=False)
    g.define_own_property_value("NaN", float("nan"), writable=False, enumerable=False, configurable=False)
    g.define_own_property_value("Infinity", float("inf"), writable=False, enumerable=False, configurable=False)
    g.define_own_property_value("globalThis", g, writable=True, enumerable=False, configurable=True)

    # Global functions
    def eval_fn_impl(t: Any, a: List[Any], i: Any) -> Any:
        if not a:
            return UNDEFINED
        if not is_string(a[0]):
            return a[0]
        return i.eval_script(a[0], i.global_env)

    eval_fn = JSNativeFunction("eval", eval_fn_impl, 1, fn_proto)
    interp.eval_fn = eval_fn
    g.define_own_property_value("eval", eval_fn, enumerable=False)
    g.define_own_property_value("parseInt", JSNativeFunction("parseInt", _js_parse_int, 2, fn_proto), enumerable=False)
    g.define_own_property_value("parseFloat", JSNativeFunction("parseFloat", _js_parse_float, 1, fn_proto), enumerable=False)
    g.define_own_property_value("isNaN", JSNativeFunction("isNaN", lambda t, a, i: math.isnan(to_number(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)
    g.define_own_property_value("isFinite", JSNativeFunction("isFinite", lambda t, a, i: math.isfinite(to_number(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)
    g.define_own_property_value("encodeURIComponent", JSNativeFunction("encodeURIComponent", lambda t, a, i: urllib.parse.quote(to_string(a[0] if a else UNDEFINED, i), safe="-_.!~*'()"), 1, fn_proto), enumerable=False)
    g.define_own_property_value("decodeURIComponent", JSNativeFunction("decodeURIComponent", lambda t, a, i: urllib.parse.unquote(to_string(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)
    g.define_own_property_value("encodeURI", JSNativeFunction("encodeURI", lambda t, a, i: urllib.parse.quote(to_string(a[0] if a else UNDEFINED, i), safe=";/?:@&=+$,#-_.!~*'()"), 1, fn_proto), enumerable=False)
    g.define_own_property_value("decodeURI", JSNativeFunction("decodeURI", lambda t, a, i: urllib.parse.unquote(to_string(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)

    # Microtasks & Timers
    def queue_microtask_fn(t: Any, a: List[Any], i: Any) -> Any:
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "queueMicrotask callback must be a function", i)
        i.event_loop.enqueue_microtask(lambda: cb.call(UNDEFINED, [], i))
        return UNDEFINED

    def set_timeout_fn(t: Any, a: List[Any], i: Any) -> float:
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "setTimeout callback must be a function", i)
        delay = to_number(a[1], i) if len(a) > 1 else 0.0
        extra = a[2:] if len(a) > 2 else []
        tid = i.event_loop.set_timeout(lambda: cb.call(UNDEFINED, extra, i), delay)
        return float(tid)

    def clear_timeout_fn(t: Any, a: List[Any], i: Any) -> Any:
        if a and not is_undefined(a[0]):
            i.event_loop.clear_timeout(int(to_number(a[0], i)))
        return UNDEFINED

    g.define_own_property_value("queueMicrotask", JSNativeFunction("queueMicrotask", queue_microtask_fn, 1, fn_proto), enumerable=False)
    g.define_own_property_value("setTimeout", JSNativeFunction("setTimeout", set_timeout_fn, 2, fn_proto), enumerable=False)
    g.define_own_property_value("clearTimeout", JSNativeFunction("clearTimeout", clear_timeout_fn, 1, fn_proto), enumerable=False)

    # Console
    console_obj = JSObject(prototype=interp.object_prototype)
    timers: Dict[str, float] = {}

    def _log(stream: Any, prefix: str = "") -> Any:
        def fn(t: Any, a: List[Any], i: Any) -> Any:
            line = " ".join(format_js_value(x, i) for x in a)
            if prefix:
                line = f"{prefix} {line}" if line else prefix
            try:
                print(line, file=stream)
            except UnicodeEncodeError:
                print(line.encode('utf-8', 'replace').decode('utf-8'), file=stream)
            return UNDEFINED
        return fn

    def console_assert(t: Any, a: List[Any], i: Any) -> Any:
        cond = to_boolean(a[0]) if a else False
        if not cond:
            msg = " ".join(format_js_value(x, i) for x in a[1:]) or "Assertion failed"
            print(f"Assertion failed: {msg}", file=i.stderr)
        return UNDEFINED

    def console_time(t: Any, a: List[Any], i: Any) -> Any:
        label = to_string(a[0], i) if a else "default"
        timers[label] = time.perf_counter()
        return UNDEFINED

    def console_time_end(t: Any, a: List[Any], i: Any) -> Any:
        label = to_string(a[0], i) if a else "default"
        start = timers.pop(label, None)
        if start is not None:
            ms = (time.perf_counter() - start) * 1000.0
            print(f"{label}: {ms:.3f}ms", file=i.stdout)
        return UNDEFINED

    console_obj.define_own_property_value("log", JSNativeFunction("log", _log(interp.stdout), 0, fn_proto))
    console_obj.define_own_property_value("info", JSNativeFunction("info", _log(interp.stdout), 0, fn_proto))
    console_obj.define_own_property_value("debug", JSNativeFunction("debug", _log(interp.stdout), 0, fn_proto))
    console_obj.define_own_property_value("warn", JSNativeFunction("warn", _log(interp.stderr, "[WARN]"), 0, fn_proto))
    console_obj.define_own_property_value("error", JSNativeFunction("error", _log(interp.stderr, "[ERROR]"), 0, fn_proto))
    console_obj.define_own_property_value("assert", JSNativeFunction("assert", console_assert, 1, fn_proto))
    console_obj.define_own_property_value("time", JSNativeFunction("time", console_time, 1, fn_proto))
    console_obj.define_own_property_value("timeEnd", JSNativeFunction("timeEnd", console_time_end, 1, fn_proto))

    g.define_own_property_value("console", console_obj, enumerable=False)
