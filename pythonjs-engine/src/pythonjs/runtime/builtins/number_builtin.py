"""Built-in Number and Boolean constructors and prototypes."""

from __future__ import annotations

import math
from typing import Any, List

from ..conversions import number_to_string, to_boolean, to_number
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSObject
from ..values import UNDEFINED, is_number


def _to_base_str(num: float, radix: int) -> str:
    if math.isnan(num) or math.isinf(num) or radix == 10:
        return number_to_string(num)
    if num == 0.0:
        return "0"
    neg = num < 0
    n = int(abs(num))
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = []
    while n > 0:
        out.append(digits[n % radix])
        n //= radix
    res = "".join(reversed(out)) or "0"
    return f"-{res}" if neg else res


def install_number_and_boolean_builtins(interp: Any) -> None:
    fn_proto = interp.function_prototype
    num_proto = interp.number_prototype
    bool_proto = interp.boolean_prototype

    def _num_val(t: Any, i: Any) -> float:
        if is_number(t):
            return float(t)
        if isinstance(t, JSObject) and hasattr(t, "_primitive_value") and is_number(t._primitive_value):
            return float(t._primitive_value)
        raise make_js_error("TypeError", "Number.prototype method requires a Number", i)

    def to_fixed(t: Any, a: List[Any], i: Any) -> str:
        n = _num_val(t, i)
        digits = int(to_number(a[0], i)) if a and a[0] is not UNDEFINED else 0
        if digits < 0 or digits > 100:
            raise make_js_error("RangeError", "toFixed() digits argument must be between 0 and 100", i)
        if math.isnan(n) or math.isinf(n):
            return number_to_string(n)
        return f"{n:.{digits}f}"

    def num_to_string(t: Any, a: List[Any], i: Any) -> str:
        n = _num_val(t, i)
        radix = int(to_number(a[0], i)) if a and a[0] is not UNDEFINED else 10
        if radix < 2 or radix > 36:
            raise make_js_error("RangeError", "toString() radix argument must be between 2 and 36", i)
        return _to_base_str(n, radix)

    num_proto.define_own_property_value("toFixed", JSNativeFunction("toFixed", to_fixed, 1, fn_proto), enumerable=False)
    num_proto.define_own_property_value("toString", JSNativeFunction("toString", num_to_string, 1, fn_proto), enumerable=False)
    num_proto.define_own_property_value("valueOf", JSNativeFunction("valueOf", lambda t, a, i: _num_val(t, i), 0, fn_proto), enumerable=False)
    num_proto.define_own_property_value("toPrecision", JSNativeFunction("toPrecision", lambda t, a, i: f"{_num_val(t, i):.{int(to_number(a[0], i))}g}" if a and a[0] is not UNDEFINED else number_to_string(_num_val(t, i)), 1, fn_proto), enumerable=False)

    def num_call(t: Any, a: List[Any], i: Any) -> float:
        return to_number(a[0], i) if a else 0.0

    def num_construct(a: List[Any], i: Any, nt: Any) -> JSObject:
        obj = JSObject(prototype=num_proto)
        obj._primitive_value = num_call(None, a, i)  # type: ignore[attr-defined]
        return obj

    num_ctor = JSNativeFunction("Number", num_call, 1, fn_proto, is_constructor=True, construct_fn=num_construct)
    num_ctor.define_own_property_value("prototype", num_proto, writable=False, enumerable=False, configurable=False)
    num_proto.define_own_property_value("constructor", num_ctor, enumerable=False)

    num_ctor.define_own_property_value("NaN", float("nan"), writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("POSITIVE_INFINITY", float("inf"), writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("NEGATIVE_INFINITY", float("-inf"), writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("MAX_SAFE_INTEGER", float(2**53 - 1), writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("MIN_SAFE_INTEGER", float(-(2**53 - 1)), writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("MAX_VALUE", 1.7976931348623157e308, writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("MIN_VALUE", 5e-324, writable=False, enumerable=False, configurable=False)
    num_ctor.define_own_property_value("EPSILON", 2.220446049250313e-16, writable=False, enumerable=False, configurable=False)

    num_ctor.define_own_property_value("isNaN", JSNativeFunction("isNaN", lambda t, a, i: bool(a and is_number(a[0]) and math.isnan(float(a[0]))), 1, fn_proto), enumerable=False)
    num_ctor.define_own_property_value("isFinite", JSNativeFunction("isFinite", lambda t, a, i: bool(a and is_number(a[0]) and math.isfinite(float(a[0]))), 1, fn_proto), enumerable=False)
    num_ctor.define_own_property_value("isInteger", JSNativeFunction("isInteger", lambda t, a, i: bool(a and is_number(a[0]) and math.isfinite(float(a[0])) and float(a[0]).is_integer()), 1, fn_proto), enumerable=False)
    num_ctor.define_own_property_value("isSafeInteger", JSNativeFunction("isSafeInteger", lambda t, a, i: bool(a and is_number(a[0]) and math.isfinite(float(a[0])) and float(a[0]).is_integer() and abs(float(a[0])) <= 2**53 - 1), 1, fn_proto), enumerable=False)
    num_ctor.define_own_property_value("parseInt", interp.global_object.get("parseInt", interp), enumerable=False)
    num_ctor.define_own_property_value("parseFloat", interp.global_object.get("parseFloat", interp), enumerable=False)

    interp.global_object.define_own_property_value("Number", num_ctor, enumerable=False)

    # Boolean
    bool_proto.define_own_property_value(
        "toString",
        JSNativeFunction("toString", lambda t, a, i: "true" if (t if isinstance(t, bool) else t._primitive_value) else "false", 0, fn_proto),
        enumerable=False,
    )
    bool_proto.define_own_property_value(
        "valueOf",
        JSNativeFunction("valueOf", lambda t, a, i: t if isinstance(t, bool) else t._primitive_value, 0, fn_proto),
        enumerable=False,
    )

    def bool_call(t: Any, a: List[Any], i: Any) -> bool:
        return to_boolean(a[0]) if a else False

    def bool_construct(a: List[Any], i: Any, nt: Any) -> JSObject:
        obj = JSObject(prototype=bool_proto)
        obj._primitive_value = bool_call(None, a, i)  # type: ignore[attr-defined]
        return obj

    bool_ctor = JSNativeFunction("Boolean", bool_call, 1, fn_proto, is_constructor=True, construct_fn=bool_construct)
    bool_ctor.define_own_property_value("prototype", bool_proto, writable=False, enumerable=False, configurable=False)
    bool_proto.define_own_property_value("constructor", bool_ctor, enumerable=False)
    interp.global_object.define_own_property_value("Boolean", bool_ctor, enumerable=False)
