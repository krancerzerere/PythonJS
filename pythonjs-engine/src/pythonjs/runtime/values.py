"""JavaScript runtime value types and property descriptors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple, Union


class _JSUndefinedType:
    """Singleton representing JavaScript `undefined`."""

    _instance: Optional[_JSUndefinedType] = None

    def __new__(cls) -> _JSUndefinedType:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "undefined"

    def __str__(self) -> str:
        return "undefined"


class _JSNullType:
    """Singleton representing JavaScript `null`."""

    _instance: Optional[_JSNullType] = None

    def __new__(cls) -> _JSNullType:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "null"

    def __str__(self) -> str:
        return "null"


UNDEFINED = _JSUndefinedType()
NULL = _JSNullType()


@dataclass(frozen=True)
class JSBigInt:
    """JavaScript BigInt arbitrary-precision integer."""

    value: int

    def __repr__(self) -> str:
        return f"{self.value}n"

    def __str__(self) -> str:
        return str(self.value)


class JSSymbol:
    """JavaScript Symbol with unique identity."""

    _registry: Dict[str, JSSymbol] = {}
    _reverse_registry: Dict[int, str] = {}

    def __init__(self, description: Optional[str] = None) -> None:
        self.description = description

    @classmethod
    def for_key(cls, key: str) -> JSSymbol:
        if key not in cls._registry:
            sym = cls(key)
            cls._registry[key] = sym
            cls._reverse_registry[id(sym)] = key
        return cls._registry[key]

    @classmethod
    def key_for(cls, sym: JSSymbol) -> Optional[str]:
        return cls._reverse_registry.get(id(sym))

    def __repr__(self) -> str:
        desc = self.description if self.description is not None else ""
        return f"Symbol({desc})"


# Well-known Symbols
SYM_ITERATOR = JSSymbol("Symbol.iterator")
SYM_ASYNC_ITERATOR = JSSymbol("Symbol.asyncIterator")
SYM_TO_STRING_TAG = JSSymbol("Symbol.toStringTag")
SYM_TO_PRIMITIVE = JSSymbol("Symbol.toPrimitive")
SYM_HAS_INSTANCE = JSSymbol("Symbol.hasInstance")
SYM_UNSCOPABLES = JSSymbol("Symbol.unscopables")

PropertyKey = Union[str, JSSymbol]


@dataclass
class PropertyDescriptor:
    """ECMAScript Property Descriptor (data or accessor)."""

    value: Any = UNDEFINED
    writable: bool = True
    enumerable: bool = True
    configurable: bool = True
    getter: Optional[Any] = None
    setter: Optional[Any] = None
    is_accessor: bool = False

    def is_data(self) -> bool:
        return not self.is_accessor


class _UnsetType:
    pass


UNSET = _UnsetType()

JSValue = Union[_JSUndefinedType, _JSNullType, bool, float, str, JSBigInt, JSSymbol, Any]


def is_undefined(val: Any) -> bool:
    return val is UNDEFINED


def is_null(val: Any) -> bool:
    return val is NULL


def is_nullish(val: Any) -> bool:
    return val is UNDEFINED or val is NULL


def is_bool(val: Any) -> bool:
    return isinstance(val, bool)


def is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def is_string(val: Any) -> bool:
    return isinstance(val, str)


def is_bigint(val: Any) -> bool:
    return isinstance(val, JSBigInt)


def is_symbol(val: Any) -> bool:
    return isinstance(val, JSSymbol)


# --- UTF-16 String Semantics Helpers ---

def to_utf16_units(s: str) -> List[str]:
    """Split a Python str into ECMAScript UTF-16 code units (1-char Python strs)."""
    units: List[str] = []
    for ch in s:
        cp = ord(ch)
        if cp <= 0xFFFF:
            units.append(ch)
        else:
            cp -= 0x10000
            units.append(chr(0xD800 + (cp >> 10)))
            units.append(chr(0xDC00 + (cp & 0x3FF)))
    return units


def from_utf16_units(units: List[str]) -> str:
    """Recombine valid surrogate pairs from UTF-16 code units into a Python str."""
    out: List[str] = []
    i = 0
    n = len(units)
    while i < n:
        c = units[i]
        if len(c) == 1 and 0xD800 <= ord(c) <= 0xDBFF and i + 1 < n and len(units[i + 1]) == 1:
            lo = ord(units[i + 1])
            if 0xDC00 <= lo <= 0xDFFF:
                cp = 0x10000 + ((ord(c) - 0xD800) << 10) + (lo - 0xDC00)
                out.append(chr(cp))
                i += 2
                continue
        out.append(c)
        i += 1
    return "".join(out)


def utf16_len(s: str) -> int:
    return sum(2 if ord(ch) > 0xFFFF else 1 for ch in s)


def utf16_slice(s: str, start: int, end: int) -> str:
    units = to_utf16_units(s)
    return from_utf16_units(units[start:end])


def utf16_unit_at(s: str, idx: int) -> Optional[str]:
    units = to_utf16_units(s)
    if 0 <= idx < len(units):
        return units[idx]
    return None


def utf16_char_code_at(s: str, idx: int) -> float:
    u = utf16_unit_at(s, idx)
    return float(ord(u)) if u is not None else float("nan")


def utf16_code_point_at(s: str, idx: int) -> Any:
    units = to_utf16_units(s)
    if not (0 <= idx < len(units)):
        return UNDEFINED
    first = ord(units[idx])
    if 0xD800 <= first <= 0xDBFF and idx + 1 < len(units):
        second = ord(units[idx + 1])
        if 0xDC00 <= second <= 0xDFFF:
            return float(0x10000 + ((first - 0xD800) << 10) + (second - 0xDC00))
    return float(first)


def py_idx_to_utf16_idx(s: str, py_idx: int) -> int:
    return sum(2 if ord(ch) > 0xFFFF else 1 for ch in s[:py_idx])


def utf16_idx_to_py_idx(s: str, u16_idx: int) -> int:
    if u16_idx <= 0:
        return 0
    cur = 0
    for py_i, ch in enumerate(s):
        if cur >= u16_idx:
            return py_i
        cur += 2 if ord(ch) > 0xFFFF else 1
    return len(s)
