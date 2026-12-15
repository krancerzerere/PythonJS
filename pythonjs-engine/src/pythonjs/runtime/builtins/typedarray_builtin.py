"""ArrayBuffer and TypedArray built-ins (Int8..Float64, Uint8Clamped)."""

from __future__ import annotations

import math
import struct
from typing import Any, Dict, List, Optional, Tuple

from ..conversions import is_callable, is_undefined, to_boolean, to_int32, to_number, to_string, to_uint32
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject, PropertyDescriptor
from ..values import SYM_ITERATOR, SYM_TO_STRING_TAG, UNDEFINED


class JSArrayBuffer(JSObject):
    """ECMAScript ArrayBuffer backed by a mutable Python bytearray."""

    def __init__(self, byte_length: int, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._data = bytearray(byte_length)

    @property
    def byte_length(self) -> int:
        return len(self._data)


def _parse_canonical_index(key: Any) -> Optional[int]:
    if not isinstance(key, str) or not key:
        return None
    if key == "0":
        return 0
    if key[0].isdigit() and key[0] != "0" and key.isdigit():
        return int(key)
    return None


def _coerce_element(kind: str, val: Any, interp: Any) -> Any:
    num = to_number(val, interp)
    if kind == "Float32":
        return float(num)
    if kind == "Float64":
        return float(num)
    if kind == "Uint8Clamped":
        if math.isnan(num) or num <= 0:
            return 0
        if num >= 255:
            return 255
        f = math.floor(num)
        if f + 0.5 < num:
            return int(f + 1)
        if num < f + 0.5:
            return int(f)
        return int(f + 1) if int(f) % 2 == 1 else int(f)
    if math.isnan(num) or math.isinf(num) or num == 0:
        iv = 0
    else:
        iv = int(math.trunc(num))
    if kind == "Int8":
        v = iv & 0xFF
        return v - 256 if v >= 128 else v
    if kind == "Uint8":
        return iv & 0xFF
    if kind == "Int16":
        v = iv & 0xFFFF
        return v - 65536 if v >= 32768 else v
    if kind == "Uint16":
        return iv & 0xFFFF
    if kind == "Int32":
        v = iv & 0xFFFFFFFF
        return v - 0x100000000 if v >= 0x80000000 else v
    if kind == "Uint32":
        return iv & 0xFFFFFFFF
    return 0


_TYPED_SPECS: Dict[str, Tuple[str, int]] = {
    "Int8Array": ("<b", 1),
    "Uint8Array": ("<B", 1),
    "Uint8ClampedArray": ("<B", 1),
    "Int16Array": ("<h", 2),
    "Uint16Array": ("<H", 2),
    "Int32Array": ("<i", 4),
    "Uint32Array": ("<I", 4),
    "Float32Array": ("<f", 4),
    "Float64Array": ("<d", 8),
}


class JSTypedArray(JSObject):
    """ECMAScript Integer-Indexed Exotic Object backed by a JSArrayBuffer."""

    def __init__(
        self,
        kind: str,
        buf: JSArrayBuffer,
        byte_offset: int,
        length: int,
        prototype: Optional[JSObject] = None,
    ) -> None:
        super().__init__(prototype=prototype)
        self._kind = kind
        self._base_kind = kind[:-5]  # e.g. 'Uint8'
        self._fmt, self._bpe = _TYPED_SPECS[kind]
        self._buffer = buf
        self._byte_offset = byte_offset
        self._length = length

    def _read_elem(self, idx: int) -> float:
        offset = self._byte_offset + idx * self._bpe
        return float(struct.unpack_from(self._fmt, self._buffer._data, offset)[0])

    def _write_elem(self, idx: int, val: Any, interp: Any) -> None:
        offset = self._byte_offset + idx * self._bpe
        coerced = _coerce_element(self._base_kind, val, interp)
        struct.pack_into(self._fmt, self._buffer._data, offset, coerced)

    def has_property(self, key: Any) -> bool:
        idx = _parse_canonical_index(key)
        if idx is not None:
            return 0 <= idx < self._length
        return super().has_property(key)

    def get(self, key: Any, interpreter: Optional[Any] = None, receiver: Optional[Any] = None) -> Any:
        idx = _parse_canonical_index(key)
        if idx is not None:
            if 0 <= idx < self._length:
                return self._read_elem(idx)
            return UNDEFINED
        if key == "length":
            return float(self._length)
        if key == "byteLength":
            return float(self._length * self._bpe)
        if key == "byteOffset":
            return float(self._byte_offset)
        if key == "buffer":
            return self._buffer
        if key == "BYTES_PER_ELEMENT":
            return float(self._bpe)
        return super().get(key, interpreter, receiver)

    def set(self, key: Any, value: Any, interpreter: Optional[Any] = None, receiver: Optional[Any] = None) -> bool:
        idx = _parse_canonical_index(key)
        if idx is not None:
            if 0 <= idx < self._length:
                self._write_elem(idx, value, interpreter)
            return True
        return super().set(key, value, interpreter, receiver)

    def own_keys(self, include_symbols: bool = False) -> List[Any]:
        keys: List[Any] = [str(i) for i in range(self._length)]
        keys.extend(super().own_keys(include_symbols=include_symbols))
        return keys


def install_typedarray_builtins(interp: Any) -> None:
    g = interp.global_object
    obj_proto = interp.object_prototype
    fn_proto = interp.function_prototype

    # ArrayBuffer
    ab_proto = JSObject(prototype=obj_proto)
    ab_proto.define_own_property_value(SYM_TO_STRING_TAG, "ArrayBuffer", writable=False, enumerable=False, configurable=True)

    def ab_ctor(t: Any, a: List[Any], i: Any) -> JSArrayBuffer:
        bl = to_number(a[0], i) if a else 0.0
        if math.isnan(bl):
            byte_len = 0
        elif bl < 0 or math.isinf(bl):
            raise make_js_error("RangeError", "Invalid array buffer length", i)
        else:
            byte_len = int(math.trunc(bl))
        return JSArrayBuffer(byte_len, prototype=ab_proto)

    def ab_slice(t: Any, a: List[Any], i: Any) -> JSArrayBuffer:
        if not isinstance(t, JSArrayBuffer):
            raise make_js_error("TypeError", "ArrayBuffer.prototype.slice called on non-ArrayBuffer", i)
        length = t.byte_length
        begin = int(math.trunc(to_number(a[0], i))) if a and not is_undefined(a[0]) else 0
        end = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else length
        first = max(length + begin, 0) if begin < 0 else min(begin, length)
        final = max(length + end, 0) if end < 0 else min(end, length)
        new_len = max(final - first, 0)
        res = JSArrayBuffer(new_len, prototype=ab_proto)
        res._data[:] = t._data[first : first + new_len]
        return res

    ab_proto.define_own_property(
        "byteLength",
        PropertyDescriptor(getter=JSNativeFunction("get byteLength", lambda t, a, i: float(t.byte_length) if isinstance(t, JSArrayBuffer) else 0.0, 0, fn_proto), enumerable=False, configurable=True, is_accessor=True),
    )
    ab_proto.define_own_property_value("slice", JSNativeFunction("slice", ab_slice, 2, fn_proto), enumerable=False)

    ab_ctor_fn = JSNativeFunction("ArrayBuffer", ab_ctor, 1, fn_proto, is_constructor=True)
    ab_ctor_fn.define_own_property_value("prototype", ab_proto, writable=False, enumerable=False, configurable=False)
    ab_ctor_fn.define_own_property_value("isView", JSNativeFunction("isView", lambda t, a, i: bool(a and isinstance(a[0], JSTypedArray)), 1, fn_proto), enumerable=False)
    ab_proto.define_own_property_value("constructor", ab_ctor_fn, enumerable=False)
    g.define_own_property_value("ArrayBuffer", ab_ctor_fn, enumerable=False)

    # Shared TypedArray prototype
    ta_proto = JSObject(prototype=obj_proto)

    def _require_ta(t: Any, i: Any, name: str) -> JSTypedArray:
        if not isinstance(t, JSTypedArray):
            raise make_js_error("TypeError", f"TypedArray.prototype.{name} called on incompatible receiver", i)
        return t

    def ta_set(t: Any, a: List[Any], i: Any) -> Any:
        ta = _require_ta(t, i, "set")
        src = a[0] if a else UNDEFINED
        offset = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else 0
        if offset < 0:
            raise make_js_error("RangeError", "offset is out of bounds", i)
        if isinstance(src, JSTypedArray):
            vals = [src._read_elem(k) for k in range(src._length)]
        elif isinstance(src, JSArray):
            vals = [src.get(str(k), i) for k in range(src.length)]
        else:
            vals = i.iterate(src)
        if offset + len(vals) > ta._length:
            raise make_js_error("RangeError", "Source is too large", i)
        for idx, v in enumerate(vals):
            ta._write_elem(offset + idx, v, i)
        return UNDEFINED

    def ta_subarray(t: Any, a: List[Any], i: Any) -> JSTypedArray:
        ta = _require_ta(t, i, "subarray")
        length = ta._length
        begin = int(math.trunc(to_number(a[0], i))) if a and not is_undefined(a[0]) else 0
        end = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else length
        first = max(length + begin, 0) if begin < 0 else min(begin, length)
        final = max(length + end, 0) if end < 0 else min(end, length)
        new_len = max(final - first, 0)
        return JSTypedArray(ta._kind, ta._buffer, ta._byte_offset + first * ta._bpe, new_len, prototype=ta.prototype)

    def ta_slice(t: Any, a: List[Any], i: Any) -> JSTypedArray:
        ta = _require_ta(t, i, "slice")
        length = ta._length
        begin = int(math.trunc(to_number(a[0], i))) if a and not is_undefined(a[0]) else 0
        end = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else length
        first = max(length + begin, 0) if begin < 0 else min(begin, length)
        final = max(length + end, 0) if end < 0 else min(end, length)
        new_len = max(final - first, 0)
        new_buf = JSArrayBuffer(new_len * ta._bpe, prototype=ab_proto)
        start_b = ta._byte_offset + first * ta._bpe
        new_buf._data[:] = ta._buffer._data[start_b : start_b + new_len * ta._bpe]
        return JSTypedArray(ta._kind, new_buf, 0, new_len, prototype=ta.prototype)

    def ta_fill(t: Any, a: List[Any], i: Any) -> JSTypedArray:
        ta = _require_ta(t, i, "fill")
        val = a[0] if a else 0.0
        length = ta._length
        start = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else 0
        end = int(math.trunc(to_number(a[2], i))) if len(a) > 2 and not is_undefined(a[2]) else length
        s = max(length + start, 0) if start < 0 else min(start, length)
        e = max(length + end, 0) if end < 0 else min(end, length)
        for idx in range(s, e):
            ta._write_elem(idx, val, i)
        return ta

    def ta_foreach(t: Any, a: List[Any], i: Any) -> Any:
        ta = _require_ta(t, i, "forEach")
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        for idx in range(ta._length):
            cb.call(this_arg, [ta._read_elem(idx), float(idx), ta], i)
        return UNDEFINED

    def ta_map(t: Any, a: List[Any], i: Any) -> JSTypedArray:
        ta = _require_ta(t, i, "map")
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        out = JSTypedArray(ta._kind, JSArrayBuffer(ta._length * ta._bpe, prototype=ab_proto), 0, ta._length, prototype=ta.prototype)
        for idx in range(ta._length):
            out._write_elem(idx, cb.call(this_arg, [ta._read_elem(idx), float(idx), ta], i), i)
        return out

    def ta_filter(t: Any, a: List[Any], i: Any) -> JSTypedArray:
        ta = _require_ta(t, i, "filter")
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        kept: List[float] = []
        for idx in range(ta._length):
            v = ta._read_elem(idx)
            if to_boolean(cb.call(this_arg, [v, float(idx), ta], i)):
                kept.append(v)
        out = JSTypedArray(ta._kind, JSArrayBuffer(len(kept) * ta._bpe, prototype=ab_proto), 0, len(kept), prototype=ta.prototype)
        for idx, v in enumerate(kept):
            out._write_elem(idx, v, i)
        return out

    def ta_reduce(t: Any, a: List[Any], i: Any) -> Any:
        ta = _require_ta(t, i, "reduce")
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        if len(a) > 1:
            acc = a[1]
            start = 0
        else:
            if ta._length == 0:
                raise make_js_error("TypeError", "Reduce of empty typed array with no initial value", i)
            acc = ta._read_elem(0)
            start = 1
        for idx in range(start, ta._length):
            acc = cb.call(UNDEFINED, [acc, ta._read_elem(idx), float(idx), ta], i)
        return acc

    def ta_indexof(t: Any, a: List[Any], i: Any) -> float:
        ta = _require_ta(t, i, "indexOf")
        if not a or not isinstance(a[0], (int, float)):
            return -1.0
        target = float(a[0])
        start = int(math.trunc(to_number(a[1], i))) if len(a) > 1 else 0
        s = max(ta._length + start, 0) if start < 0 else start
        for idx in range(s, ta._length):
            if ta._read_elem(idx) == target:
                return float(idx)
        return -1.0

    def ta_includes(t: Any, a: List[Any], i: Any) -> bool:
        ta = _require_ta(t, i, "includes")
        if not a or not isinstance(a[0], (int, float)):
            return False
        target = float(a[0])
        for idx in range(ta._length):
            v = ta._read_elem(idx)
            if v == target or (math.isnan(v) and math.isnan(target)):
                return True
        return False

    def ta_join(t: Any, a: List[Any], i: Any) -> str:
        ta = _require_ta(t, i, "join")
        sep = "," if not a or is_undefined(a[0]) else to_string(a[0], i)
        return sep.join(to_string(ta._read_elem(idx), i) for idx in range(ta._length))

    def ta_iterator(t: Any, a: List[Any], i: Any) -> JSObject:
        ta = _require_ta(t, i, "[Symbol.iterator]")
        state = {"idx": 0}
        it = JSObject(prototype=obj_proto)

        def next_fn(_t: Any, _a: List[Any], _i: Any) -> JSObject:
            res = JSObject(prototype=obj_proto)
            if state["idx"] < ta._length:
                res.set("value", ta._read_elem(state["idx"]))
                res.set("done", False)
                state["idx"] += 1
            else:
                res.set("value", UNDEFINED)
                res.set("done", True)
            return res

        it.define_own_property_value("next", JSNativeFunction("next", next_fn, 0, fn_proto), enumerable=False)
        it.define_own_property_value(SYM_ITERATOR, JSNativeFunction("[Symbol.iterator]", lambda _t, _a, _i: it, 0, fn_proto), enumerable=False)
        return it

    ta_proto.define_own_property_value("set", JSNativeFunction("set", ta_set, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("subarray", JSNativeFunction("subarray", ta_subarray, 2, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("slice", JSNativeFunction("slice", ta_slice, 2, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("fill", JSNativeFunction("fill", ta_fill, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("forEach", JSNativeFunction("forEach", ta_foreach, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("map", JSNativeFunction("map", ta_map, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("filter", JSNativeFunction("filter", ta_filter, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("reduce", JSNativeFunction("reduce", ta_reduce, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("indexOf", JSNativeFunction("indexOf", ta_indexof, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("includes", JSNativeFunction("includes", ta_includes, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("join", JSNativeFunction("join", ta_join, 1, fn_proto), enumerable=False)
    ta_proto.define_own_property_value("toString", JSNativeFunction("toString", ta_join, 0, fn_proto), enumerable=False)
    ta_proto.define_own_property_value(SYM_ITERATOR, JSNativeFunction("[Symbol.iterator]", ta_iterator, 0, fn_proto), enumerable=False)

    for kind, (_fmt, bpe) in _TYPED_SPECS.items():
        proto = JSObject(prototype=ta_proto)
        proto.define_own_property_value(SYM_TO_STRING_TAG, kind, writable=False, enumerable=False, configurable=True)
        proto.define_own_property_value("BYTES_PER_ELEMENT", float(bpe), writable=False, enumerable=False, configurable=False)

        def _make_ctor(k: str, k_bpe: int, k_proto: JSObject) -> JSNativeFunction:
            def ctor(t: Any, a: List[Any], i: Any) -> JSTypedArray:
                arg0 = a[0] if a else UNDEFINED
                if isinstance(arg0, JSArrayBuffer):
                    byte_offset = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else 0
                    if byte_offset < 0 or byte_offset % k_bpe != 0 or byte_offset > arg0.byte_length:
                        raise make_js_error("RangeError", "Invalid byteOffset for TypedArray", i)
                    if len(a) > 2 and not is_undefined(a[2]):
                        length = int(math.trunc(to_number(a[2], i)))
                        if length < 0 or byte_offset + length * k_bpe > arg0.byte_length:
                            raise make_js_error("RangeError", "Invalid length for TypedArray", i)
                    else:
                        rem = arg0.byte_length - byte_offset
                        if rem % k_bpe != 0:
                            raise make_js_error("RangeError", "Byte length of buffer must be a multiple of element size", i)
                        length = rem // k_bpe
                    return JSTypedArray(k, arg0, byte_offset, length, prototype=k_proto)
                if isinstance(arg0, JSTypedArray):
                    buf = JSArrayBuffer(arg0._length * k_bpe, prototype=ab_proto)
                    ta = JSTypedArray(k, buf, 0, arg0._length, prototype=k_proto)
                    for idx in range(arg0._length):
                        ta._write_elem(idx, arg0._read_elem(idx), i)
                    return ta
                if isinstance(arg0, JSArray):
                    buf = JSArrayBuffer(arg0.length * k_bpe, prototype=ab_proto)
                    ta = JSTypedArray(k, buf, 0, arg0.length, prototype=k_proto)
                    for idx in range(arg0.length):
                        ta._write_elem(idx, arg0.get(str(idx), i), i)
                    return ta
                if isinstance(arg0, JSObject) and arg0.has_property(SYM_ITERATOR):
                    vals = i.iterate(arg0)
                    buf = JSArrayBuffer(len(vals) * k_bpe, prototype=ab_proto)
                    ta = JSTypedArray(k, buf, 0, len(vals), prototype=k_proto)
                    for idx, v in enumerate(vals):
                        ta._write_elem(idx, v, i)
                    return ta
                num = to_number(arg0, i)
                if math.isnan(num) or num == 0:
                    length = 0
                elif num < 0 or math.isinf(num):
                    raise make_js_error("RangeError", "Invalid typed array length", i)
                else:
                    length = int(math.trunc(num))
                buf = JSArrayBuffer(length * k_bpe, prototype=ab_proto)
                return JSTypedArray(k, buf, 0, length, prototype=k_proto)

            c_fn = JSNativeFunction(k, ctor, 3, fn_proto, is_constructor=True)
            c_fn.define_own_property_value("prototype", k_proto, writable=False, enumerable=False, configurable=False)
            c_fn.define_own_property_value("BYTES_PER_ELEMENT", float(k_bpe), writable=False, enumerable=False, configurable=False)
            k_proto.define_own_property_value("constructor", c_fn, enumerable=False)
            return c_fn

        ctor_fn = _make_ctor(kind, bpe, proto)
        g.define_own_property_value(kind, ctor_fn, enumerable=False)
