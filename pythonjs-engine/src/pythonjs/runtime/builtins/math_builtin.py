"""Built-in Math object for PythonJS."""

from __future__ import annotations

import math
import random
from typing import Any, List

from ..conversions import to_int32, to_number
from ..functions import JSNativeFunction
from ..objects import JSObject
from ..values import SYM_TO_STRING_TAG, UNDEFINED


def _js_round(x: float) -> float:
    if math.isnan(x) or math.isinf(x) or x == 0.0:
        return x
    if -0.5 <= x < 0.0:
        return -0.0
    return float(math.floor(x + 0.5))


def _js_sign(x: float) -> float:
    if math.isnan(x) or x == 0.0:
        return x
    return 1.0 if x > 0 else -1.0


def _js_max(args: List[Any], i: Any) -> float:
    if not args:
        return float("-inf")
    best = float("-inf")
    for a in args:
        n = to_number(a, i)
        if math.isnan(n):
            return float("nan")
        if n > best or (n == 0.0 and best == 0.0 and math.copysign(1.0, n) > math.copysign(1.0, best)):
            best = n
    return best


def _js_min(args: List[Any], i: Any) -> float:
    if not args:
        return float("inf")
    best = float("inf")
    for a in args:
        n = to_number(a, i)
        if math.isnan(n):
            return float("nan")
        if n < best or (n == 0.0 and best == 0.0 and math.copysign(1.0, n) < math.copysign(1.0, best)):
            best = n
    return best


def _js_clz32(x: Any, i: Any) -> float:
    n = to_int32(x, i) & 0xFFFFFFFF
    if n == 0:
        return 32.0
    return float(32 - n.bit_length())


def _js_imul(a: Any, b: Any, i: Any) -> float:
    ia = to_int32(a, i)
    ib = to_int32(b, i)
    res = (ia * ib) & 0xFFFFFFFF
    if res >= 2**31:
        res -= 2**32
    return float(res)


def _safe_unary(fn: Any) -> Any:
    def wrapper(t: Any, a: List[Any], i: Any) -> float:
        x = to_number(a[0] if a else UNDEFINED, i)
        if math.isnan(x):
            return float("nan")
        try:
            return float(fn(x))
        except ValueError:
            return float("nan")

    return wrapper


def install_math_builtins(interp: Any) -> None:
    math_obj = JSObject(prototype=interp.object_prototype)
    fn_proto = interp.function_prototype

    math_obj.define_own_property_value(SYM_TO_STRING_TAG, "Math", writable=False, enumerable=False, configurable=True)

    constants = {
        "E": math.e,
        "LN2": math.log(2),
        "LN10": math.log(10),
        "LOG2E": math.log2(math.e),
        "LOG10E": math.log10(math.e),
        "PI": math.pi,
        "SQRT1_2": math.sqrt(0.5),
        "SQRT2": math.sqrt(2),
    }
    for k, v in constants.items():
        math_obj.define_own_property_value(k, v, writable=False, enumerable=False, configurable=False)

    methods = {
        "abs": (_safe_unary(abs), 1),
        "ceil": (_safe_unary(math.ceil), 1),
        "floor": (_safe_unary(math.floor), 1),
        "round": (_safe_unary(_js_round), 1),
        "trunc": (_safe_unary(math.trunc), 1),
        "sqrt": (_safe_unary(math.sqrt), 1),
        "cbrt": (_safe_unary(lambda x: math.copysign(abs(x) ** (1 / 3), x)), 1),
        "sin": (_safe_unary(math.sin), 1),
        "cos": (_safe_unary(math.cos), 1),
        "tan": (_safe_unary(math.tan), 1),
        "asin": (_safe_unary(math.asin), 1),
        "acos": (_safe_unary(math.acos), 1),
        "atan": (_safe_unary(math.atan), 1),
        "sinh": (_safe_unary(math.sinh), 1),
        "cosh": (_safe_unary(math.cosh), 1),
        "tanh": (_safe_unary(math.tanh), 1),
        "log": (_safe_unary(lambda x: float("-inf") if x == 0.0 else math.log(x)), 1),
        "log10": (_safe_unary(lambda x: float("-inf") if x == 0.0 else math.log10(x)), 1),
        "log2": (_safe_unary(lambda x: float("-inf") if x == 0.0 else math.log2(x)), 1),
        "log1p": (_safe_unary(lambda x: float("-inf") if x == -1.0 else math.log1p(x)), 1),
        "exp": (_safe_unary(math.exp), 1),
        "expm1": (_safe_unary(math.expm1), 1),
        "sign": (_safe_unary(_js_sign), 1),
        "atan2": (lambda t, a, i: math.atan2(to_number(a[0] if len(a) > 0 else UNDEFINED, i), to_number(a[1] if len(a) > 1 else UNDEFINED, i)), 2),
        "pow": (lambda t, a, i: float(to_number(a[0] if len(a) > 0 else UNDEFINED, i) ** to_number(a[1] if len(a) > 1 else UNDEFINED, i)) if not math.isnan(to_number(a[1] if len(a) > 1 else UNDEFINED, i)) else float("nan"), 2),
        "max": (lambda t, a, i: _js_max(a, i), 2),
        "min": (lambda t, a, i: _js_min(a, i), 2),
        "random": (lambda t, a, i: random.random(), 0),
        "clz32": (lambda t, a, i: _js_clz32(a[0] if a else UNDEFINED, i), 1),
        "imul": (lambda t, a, i: _js_imul(a[0] if len(a) > 0 else UNDEFINED, a[1] if len(a) > 1 else UNDEFINED, i), 2),
        "hypot": (lambda t, a, i: math.hypot(*[to_number(x, i) for x in a]), 2),
    }
    for name, (fn, length) in methods.items():
        math_obj.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("Math", math_obj, enumerable=False)
