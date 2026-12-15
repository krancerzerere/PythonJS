"""ECMAScript type conversion, coercion, and equality operations."""

from __future__ import annotations

import math
from typing import Any, Optional

from .errors import make_js_error
from .values import (
    NULL,
    SYM_TO_PRIMITIVE,
    UNDEFINED,
    JSBigInt,
    JSSymbol,
    is_bigint,
    is_bool,
    is_null,
    is_nullish,
    is_number,
    is_string,
    is_symbol,
    is_undefined,
)


def is_object(val: Any) -> bool:
    from .objects import JSObject

    return isinstance(val, JSObject)


def is_callable(val: Any) -> bool:
    from .functions import JSBoundFunction, JSCallable

    return isinstance(val, (JSCallable, JSBoundFunction)) or getattr(val, "is_callable", False)


def js_typeof(val: Any) -> str:
    """Implements JavaScript `typeof` operator semantics."""
    if is_undefined(val):
        return "undefined"
    if is_null(val):
        return "object"  # Historic JS behavior
    if is_bool(val):
        return "boolean"
    if is_number(val):
        return "number"
    if is_string(val):
        return "string"
    if is_bigint(val):
        return "bigint"
    if is_symbol(val):
        return "symbol"
    if is_callable(val):
        return "function"
    return "object"


def to_boolean(val: Any) -> bool:
    """ECMAScript ToBoolean."""
    if is_undefined(val) or is_null(val):
        return False
    if is_bool(val):
        return val
    if is_number(val):
        f = float(val)
        return f != 0.0 and not math.isnan(f)
    if is_string(val):
        return len(val) > 0
    if is_bigint(val):
        return val.value != 0
    # Symbols and all Objects (including `new Boolean(false)` and `[]`) are truthy
    return True


def to_primitive(val: Any, hint: str = "default", interpreter: Optional[Any] = None) -> Any:
    """ECMAScript ToPrimitive(input, preferredType)."""
    from .objects import JSObject

    if not isinstance(val, JSObject):
        return val

    # Check @@toPrimitive
    exotic = val.get(SYM_TO_PRIMITIVE, interpreter)
    if not is_nullish(exotic):
        if not is_callable(exotic):
            raise make_js_error("TypeError", "Symbol.toPrimitive is not a function", interpreter)
        res = exotic.call(val, [hint], interpreter)
        if isinstance(res, JSObject):
            raise make_js_error("TypeError", "Cannot convert object to primitive value", interpreter)
        return res

    order = ("string", "number") if hint == "string" else ("number", "string")
    for method_name in order:
        fn_name = "toString" if method_name == "string" else "valueOf"
        fn = val.get(fn_name, interpreter)
        if is_callable(fn):
            res = fn.call(val, [], interpreter)
            if not isinstance(res, JSObject):
                return res
    raise make_js_error("TypeError", "Cannot convert object to primitive value", interpreter)


def to_number(val: Any, interpreter: Optional[Any] = None) -> float:
    """ECMAScript ToNumber."""
    if is_undefined(val):
        return float("nan")
    if is_null(val):
        return 0.0
    if is_bool(val):
        return 1.0 if val else 0.0
    if is_number(val):
        return float(val)
    if is_string(val):
        s = val.strip()
        if s == "":
            return 0.0
        if s == "Infinity" or s == "+Infinity":
            return float("inf")
        if s == "-Infinity":
            return float("-inf")
        if s.lower().startswith(("0x", "0b", "0o")):
            try:
                base = {"0x": 16, "0b": 2, "0o": 8}[s[:2].lower()]
                return float(int(s[2:], base))
            except ValueError:
                return float("nan")
        try:
            # Reject Python-specific strings like 'nan' or 'inf' (case-insensitive) that JS rejects
            if s.lower() in ("nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
                return float("nan")
            return float(s)
        except ValueError:
            return float("nan")
    if is_bigint(val):
        raise make_js_error("TypeError", "Cannot convert a BigInt value to a number", interpreter)
    if is_symbol(val):
        raise make_js_error("TypeError", "Cannot convert a Symbol value to a number", interpreter)
    prim = to_primitive(val, "number", interpreter)
    return to_number(prim, interpreter)


def to_int32(val: Any, interpreter: Optional[Any] = None) -> int:
    """ECMAScript ToInt32."""
    num = to_number(val, interpreter)
    if math.isnan(num) or math.isinf(num) or num == 0.0:
        return 0
    n = int(math.trunc(num)) % (2**32)
    if n >= 2**31:
        n -= 2**32
    return n


def to_uint32(val: Any, interpreter: Optional[Any] = None) -> int:
    """ECMAScript ToUint32."""
    num = to_number(val, interpreter)
    if math.isnan(num) or math.isinf(num) or num == 0.0:
        return 0
    return int(math.trunc(num)) % (2**32)


def number_to_string(num: float) -> str:
    """Format a JS Number according to ECMAScript Number::toString."""
    if math.isnan(num):
        return "NaN"
    if num == 0.0:
        return "0"
    if math.isinf(num):
        return "Infinity" if num > 0 else "-Infinity"
    if num.is_integer() and abs(num) < 1e21:
        return str(int(num))
    # Use Python's repr-like float formatting, stripping trailing .0 if any
    s = repr(num)
    if s.endswith(".0") and "e" not in s:
        s = s[:-2]
    return s


def to_string(val: Any, interpreter: Optional[Any] = None) -> str:
    """ECMAScript ToString."""
    if is_undefined(val):
        return "undefined"
    if is_null(val):
        return "null"
    if is_bool(val):
        return "true" if val else "false"
    if is_number(val):
        return number_to_string(float(val))
    if is_string(val):
        return val
    if is_bigint(val):
        return str(val.value)
    if is_symbol(val):
        raise make_js_error("TypeError", "Cannot convert a Symbol value to a string", interpreter)
    prim = to_primitive(val, "string", interpreter)
    return to_string(prim, interpreter)


def to_property_key(val: Any, interpreter: Optional[Any] = None) -> Any:
    """ECMAScript ToPropertyKey -> str | JSSymbol."""
    prim = to_primitive(val, "string", interpreter)
    if is_symbol(prim):
        return prim
    return to_string(prim, interpreter)


def same_value(x: Any, y: Any) -> bool:
    """ECMAScript SameValue (used by Object.is)."""
    if is_number(x) and is_number(y):
        fx, fy = float(x), float(y)
        if math.isnan(fx) and math.isnan(fy):
            return True
        if fx == 0.0 and fy == 0.0:
            return math.copysign(1.0, fx) == math.copysign(1.0, fy)
        return fx == fy
    return strict_equals(x, y)


def same_value_zero(x: Any, y: Any) -> bool:
    """ECMAScript SameValueZero (used by Map, Set, Array.prototype.includes)."""
    if is_number(x) and is_number(y):
        fx, fy = float(x), float(y)
        if math.isnan(fx) and math.isnan(fy):
            return True
        return fx == fy
    return strict_equals(x, y)


def strict_equals(x: Any, y: Any) -> bool:
    """ECMAScript Strict Equality Comparison (===)."""
    if is_undefined(x) and is_undefined(y):
        return True
    if is_null(x) and is_null(y):
        return True
    if is_bool(x) and is_bool(y):
        return x is y
    if is_number(x) and is_number(y):
        fx, fy = float(x), float(y)
        if math.isnan(fx) or math.isnan(fy):
            return False
        return fx == fy
    if is_string(x) and is_string(y):
        return x == y
    if is_bigint(x) and is_bigint(y):
        return x.value == y.value
    if is_symbol(x) and is_symbol(y):
        return x is y
    if is_object(x) and is_object(y):
        return x is y
    return False


def abstract_equals(x: Any, y: Any, interpreter: Optional[Any] = None) -> bool:
    """ECMAScript Abstract Equality Comparison (==)."""
    # Same type
    if js_typeof(x) == js_typeof(y) and not (is_null(x) ^ is_null(y)):
        return strict_equals(x, y)

    # null == undefined
    if (is_null(x) and is_undefined(y)) or (is_undefined(x) and is_null(y)):
        return True

    # Number == String
    if is_number(x) and is_string(y):
        return strict_equals(x, to_number(y, interpreter))
    if is_string(x) and is_number(y):
        return strict_equals(to_number(x, interpreter), y)

    # BigInt == String
    if is_bigint(x) and is_string(y):
        try:
            return x.value == int(y.strip())
        except ValueError:
            return False
    if is_string(x) and is_bigint(y):
        return abstract_equals(y, x, interpreter)

    # Boolean == anything
    if is_bool(x):
        return abstract_equals(1.0 if x else 0.0, y, interpreter)
    if is_bool(y):
        return abstract_equals(x, 1.0 if y else 0.0, interpreter)

    # Object == primitive
    if is_object(x) and (is_string(y) or is_number(y) or is_bigint(y) or is_symbol(y)):
        return abstract_equals(to_primitive(x, "default", interpreter), y, interpreter)
    if is_object(y) and (is_string(x) or is_number(x) or is_bigint(x) or is_symbol(x)):
        return abstract_equals(x, to_primitive(y, "default", interpreter), interpreter)

    # BigInt == Number
    if is_bigint(x) and is_number(y):
        fy = float(y)
        if math.isnan(fy) or math.isinf(fy):
            return False
        return x.value == fy
    if is_number(x) and is_bigint(y):
        return abstract_equals(y, x, interpreter)

    return False
