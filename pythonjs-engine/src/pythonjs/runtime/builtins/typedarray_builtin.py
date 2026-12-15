"""ArrayBuffer and TypedArray built-ins (Int8..Float64, Uint8Clamped)."""

from __future__ import annotations

import math
import struct
from typing import Any, Dict, List, Optional, Tuple

from ..conversions import is_callable, is_undefined, to_boolean, to_int32, to_number, to_string, to_uint32
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject, PropertyDescriptor
from ..values import JSBigInt, SYM_ITERATOR, SYM_TO_STRING_TAG, UNDEFINED


class JSArrayBuffer(JSObject):
    """ECMAScript ArrayBuffer backed by a mutable Python bytearray."""

    def __init__(self, byte_length: int, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._data = bytearray(byte_length)

    @property
    def byte_length(self) -> int:
        return len(self._data)


class JSSharedArrayBuffer(JSObject):
    """ECMAScript SharedArrayBuffer backed by a mutable Python bytearray."""

    def __init__(self, byte_length: int, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._data = bytearray(byte_length)

    @property
    def byte_length(self) -> int:
        return len(self._data)


class JSDataView(JSObject):
    """ECMAScript DataView for ArrayBuffer and SharedArrayBuffer storage."""

    _FORMATS = {
        "Int8": "<b",
        "Uint8": "<B",
        "Int16": "<h",
        "Uint16": "<H",
        "Int32": "<i",
        "Uint32": "<I",
        "BigInt64": "<q",
        "BigUint64": "<Q",
        "Float32": "<f",
        "Float64": "<d",
    }
    _BYTE_LENGTHS = {"Int8": 1, "Uint8": 1, "Int16": 2, "Uint16": 2, "Int32": 4, "Uint32": 4, "BigInt64": 8, "BigUint64": 8, "Float32": 4, "Float64": 8}

    def __init__(self, buffer: Any, byte_offset: int, byte_length: Optional[int], prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._buffer = buffer
        self._byte_offset = byte_offset
        self._byte_length = buffer.byte_length - byte_offset if byte_length is None else byte_length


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
    ab_ctor_fn.define_own_property_value("isView", JSNativeFunction("isView", lambda t, a, i: bool(a and isinstance(a[0], (JSTypedArray, JSDataView))), 1, fn_proto), enumerable=False)
    ab_proto.define_own_property_value("constructor", ab_ctor_fn, enumerable=False)
    g.define_own_property_value("ArrayBuffer", ab_ctor_fn, enumerable=False)

    # SharedArrayBuffer
    sab_proto = JSObject(prototype=obj_proto)
    sab_proto.define_own_property_value(SYM_TO_STRING_TAG, "SharedArrayBuffer", writable=False, enumerable=False, configurable=True)

    def sab_ctor(t: Any, a: List[Any], i: Any) -> JSSharedArrayBuffer:
        bl = to_number(a[0], i) if a else 0.0
        if math.isnan(bl):
            byte_len = 0
        elif bl < 0 or math.isinf(bl):
            raise make_js_error("RangeError", "Invalid shared array buffer length", i)
        else:
            byte_len = int(math.trunc(bl))
        return JSSharedArrayBuffer(byte_len, prototype=sab_proto)

    def sab_slice(t: Any, a: List[Any], i: Any) -> JSSharedArrayBuffer:
        if not isinstance(t, JSSharedArrayBuffer):
            raise make_js_error("TypeError", "SharedArrayBuffer.prototype.slice called on non-SharedArrayBuffer", i)
        length = t.byte_length
        begin = int(math.trunc(to_number(a[0], i))) if a and not is_undefined(a[0]) else 0
        end = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else length
        first = max(length + begin, 0) if begin < 0 else min(begin, length)
        final = max(length + end, 0) if end < 0 else min(end, length)
        new_len = max(final - first, 0)
        res = JSSharedArrayBuffer(new_len, prototype=sab_proto)
        res._data[:] = t._data[first : first + new_len]
        return res

    sab_proto.define_own_property(
        "byteLength",
        PropertyDescriptor(getter=JSNativeFunction("get byteLength", lambda t, a, i: float(t.byte_length) if isinstance(t, JSSharedArrayBuffer) else 0.0, 0, fn_proto), enumerable=False, configurable=True, is_accessor=True),
    )
    sab_proto.define_own_property_value("slice", JSNativeFunction("slice", sab_slice, 2, fn_proto), enumerable=False)

    sab_ctor_fn = JSNativeFunction("SharedArrayBuffer", sab_ctor, 1, fn_proto, is_constructor=True)
    sab_ctor_fn.define_own_property_value("prototype", sab_proto, writable=False, enumerable=False, configurable=False)
    sab_proto.define_own_property_value("constructor", sab_ctor_fn, enumerable=False)
    g.define_own_property_value("SharedArrayBuffer", sab_ctor_fn, enumerable=False)

    # DataView
    dv_proto = JSObject(prototype=obj_proto)
    dv_proto.define_own_property_value(SYM_TO_STRING_TAG, "DataView", writable=False, enumerable=False, configurable=True)

    def dv_require(t: Any, i: Any) -> JSDataView:
        if not isinstance(t, JSDataView):
            raise make_js_error("TypeError", "Incompatible DataView receiver", i)
        return t

    def dv_offset(view: JSDataView, offset: Any, byte_length: int, i: Any) -> int:
        pos = int(math.trunc(to_number(offset, i))) if not is_undefined(offset) else 0
        if pos < 0 or pos + byte_length > view._byte_length:
            raise make_js_error("RangeError", "Offset is outside the bounds of the DataView", i)
        return pos

    def dv_get(t: Any, a: List[Any], i: Any) -> Any:
        view = dv_require(t, i)
        name = getattr(i, "_dv_get_name", "")
        del name
        return UNDEFINED

    def make_dv_get(name: str) -> Any:
        def get_fn(t: Any, a: List[Any], i: Any) -> Any:
            view = dv_require(t, i)
            pos = dv_offset(view, a[0] if a else UNDEFINED, JSDataView._BYTE_LENGTHS[name], i)
            fmt = JSDataView._FORMATS[name]
            le = bool(a[1]) if len(a) > 1 and name not in ("Int8", "Uint8") else False
            if name not in ("Int8", "Uint8"):
                fmt = fmt[1:] if le else ">" + fmt[1:]
            try:
                val = struct.unpack_from(fmt, view._buffer._data, view._byte_offset + pos)[0]
            except struct.error:
                raise make_js_error("RangeError", "Offset is outside the bounds of the DataView", i)
            if name.startswith("Big"):
                return JSBigInt(val)
            return float(val)
        return get_fn

    def make_dv_set(name: str) -> Any:
        def set_fn(t: Any, a: List[Any], i: Any) -> Any:
            view = dv_require(t, i)
            pos = dv_offset(view, a[0] if a else UNDEFINED, JSDataView._BYTE_LENGTHS[name], i)
            val = a[1] if len(a) > 1 else 0
            if name.startswith("Big"):
                val = val.value if isinstance(val, JSBigInt) else int(to_number(val, i))
            elif name.startswith(("Int", "Uint")):
                val = int(math.trunc(to_number(val, i)))
            else:
                val = float(to_number(val, i))
            fmt = JSDataView._FORMATS[name]
            le = bool(a[2]) if len(a) > 2 and name not in ("Int8", "Uint8") else False
            if name not in ("Int8", "Uint8"):
                fmt = fmt[1:] if le else ">" + fmt[1:]
            try:
                struct.pack_into(fmt, view._buffer._data, view._byte_offset + pos, val)
            except (struct.error, OverflowError):
                raise make_js_error("RangeError", "Offset is outside the bounds of the DataView", i)
            return UNDEFINED
        return set_fn

    def dv_ctor(t: Any, a: List[Any], i: Any) -> JSDataView:
        buffer = a[0] if a else UNDEFINED
        if not isinstance(buffer, (JSArrayBuffer, JSSharedArrayBuffer)):
            raise make_js_error("TypeError", "DataView constructor requires an ArrayBuffer or SharedArrayBuffer", i)
        offset = int(math.trunc(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else 0
        if offset < 0 or offset > buffer.byte_length:
            raise make_js_error("RangeError", "Invalid DataView byteOffset", i)
        byte_length = None
        if len(a) > 2 and not is_undefined(a[2]):
            byte_length = int(math.trunc(to_number(a[2], i)))
            if byte_length < 0 or offset + byte_length > buffer.byte_length:
                raise make_js_error("RangeError", "Invalid DataView byteLength", i)
        return JSDataView(buffer, offset, byte_length, prototype=dv_proto)

    dv_ctor_fn = JSNativeFunction("DataView", dv_ctor, 3, fn_proto, is_constructor=True)
    dv_ctor_fn.define_own_property_value("prototype", dv_proto, writable=False, enumerable=False, configurable=False)
    dv_proto.define_own_property_value("constructor", dv_ctor_fn, enumerable=False)
    dv_proto.define_own_property(
        "buffer",
        PropertyDescriptor(getter=JSNativeFunction("get buffer", lambda t, a, i: dv_require(t, i)._buffer, 0, fn_proto), enumerable=False, configurable=True, is_accessor=True),
    )
    dv_proto.define_own_property(
        "byteOffset",
        PropertyDescriptor(getter=JSNativeFunction("get byteOffset", lambda t, a, i: float(dv_require(t, i)._byte_offset), 0, fn_proto), enumerable=False, configurable=True, is_accessor=True),
    )
    dv_proto.define_own_property(
        "byteLength",
        PropertyDescriptor(getter=JSNativeFunction("get byteLength", lambda t, a, i: float(dv_require(t, i)._byte_length), 0, fn_proto), enumerable=False, configurable=True, is_accessor=True),
    )
    for name in JSDataView._FORMATS:
        dv_proto.define_own_property_value(f"get{name}", JSNativeFunction(f"get{name}", make_dv_get(name), 2, fn_proto), enumerable=False)
        dv_proto.define_own_property_value(f"set{name}", JSNativeFunction(f"set{name}", make_dv_set(name), 3, fn_proto), enumerable=False)
    g.define_own_property_value("DataView", dv_ctor_fn, enumerable=False)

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
                if isinstance(arg0, (JSArrayBuffer, JSSharedArrayBuffer)):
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

    # Atomics
    atomics_obj = JSObject(prototype=obj_proto)

    def atomics_validate(ta: Any, index: Any, i: Any) -> int:
        if not isinstance(ta, JSTypedArray):
            raise make_js_error("TypeError", "Atomics operation requires a TypedArray", i)
        if ta._kind not in ("Int8Array", "Uint8Array", "Int16Array", "Uint16Array", "Int32Array", "Uint32Array", "BigInt64Array", "BigUint64Array"):
            raise make_js_error("TypeError", "Atomics operation requires an integer TypedArray", i)
        if not isinstance(ta._buffer, JSSharedArrayBuffer):
            raise make_js_error("TypeError", "Atomics operation requires a SharedArrayBuffer view", i)
        idx = int(math.trunc(to_number(index, i))) if not is_undefined(index) else 0
        if idx < 0 or idx >= ta._length:
            raise make_js_error("RangeError", "Atomics index is out of bounds", i)
        return idx

    def atomics_load(t: Any, a: List[Any], i: Any) -> Any:
        ta = a[0] if a else UNDEFINED
        idx = atomics_validate(ta, a[1] if len(a) > 1 else UNDEFINED, i)
        return ta._read_elem(idx)

    def atomics_store(t: Any, a: List[Any], i: Any) -> Any:
        ta = a[0] if a else UNDEFINED
        idx = atomics_validate(ta, a[1] if len(a) > 1 else UNDEFINED, i)
        value = a[2] if len(a) > 2 else 0
        ta._write_elem(idx, value, i)
        return ta._read_elem(idx)

    def atomics_compare_exchange(t: Any, a: List[Any], i: Any) -> Any:
        ta = a[0] if a else UNDEFINED
        idx = atomics_validate(ta, a[1] if len(a) > 1 else UNDEFINED, i)
        expected = to_number(a[2], i) if len(a) > 2 else 0.0
        replacement = a[3] if len(a) > 3 else 0
        old = ta._read_elem(idx)
        if old == expected:
            ta._write_elem(idx, replacement, i)
        return old

    def atomics_exchange(t: Any, a: List[Any], i: Any) -> Any:
        ta = a[0] if a else UNDEFINED
        idx = atomics_validate(ta, a[1] if len(a) > 1 else UNDEFINED, i)
        old = ta._read_elem(idx)
        ta._write_elem(idx, a[2] if len(a) > 2 else 0, i)
        return old

    def atomics_arithmetic(op: str) -> Any:
        def fn(t: Any, a: List[Any], i: Any) -> Any:
            ta = a[0] if a else UNDEFINED
            idx = atomics_validate(ta, a[1] if len(a) > 1 else UNDEFINED, i)
            operand = to_number(a[2], i) if len(a) > 2 else 0.0
            old = ta._read_elem(idx)
            if op == "add":
                new = old + operand
            elif op == "sub":
                new = old - operand
            elif op == "and":
                new = int(old) & int(operand)
            elif op == "or":
                new = int(old) | int(operand)
            else:
                new = int(old) ^ int(operand)
            ta._write_elem(idx, new, i)
            return old
        return fn

    atomics_obj.define_own_property_value("add", JSNativeFunction("add", atomics_arithmetic("add"), 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("and", JSNativeFunction("and", atomics_arithmetic("and"), 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("sub", JSNativeFunction("sub", atomics_arithmetic("sub"), 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("or", JSNativeFunction("or", atomics_arithmetic("or"), 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("xor", JSNativeFunction("xor", atomics_arithmetic("xor"), 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("load", JSNativeFunction("load", atomics_load, 2, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("store", JSNativeFunction("store", atomics_store, 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("exchange", JSNativeFunction("exchange", atomics_exchange, 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("compareExchange", JSNativeFunction("compareExchange", atomics_compare_exchange, 4, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("isLockFree", JSNativeFunction("isLockFree", lambda t, a, i: (to_int32(a[0], i) if a else 0) in (1, 2, 4), 1, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("wait", JSNativeFunction("wait", lambda t, a, i: "not-equal" if not a or not isinstance(a[0], JSTypedArray) or a[0]._read_elem(int(to_number(a[1], i))) != to_number(a[2], i) else "timed-out", 4, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value("notify", JSNativeFunction("notify", lambda t, a, i: 0.0, 3, fn_proto), enumerable=False)
    atomics_obj.define_own_property_value(SYM_TO_STRING_TAG, "Atomics", writable=False, enumerable=False, configurable=True)
    g.define_own_property_value("Atomics", atomics_obj, enumerable=False)
