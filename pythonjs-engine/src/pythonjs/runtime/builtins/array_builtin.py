"""Built-in Array constructor, Array.prototype methods, and array iterator."""

from __future__ import annotations

import functools
from typing import Any, List

from ..conversions import is_callable, same_value_zero, strict_equals, to_boolean, to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import SYM_ITERATOR, UNDEFINED, is_number, is_undefined


def _make_array_iterator(arr: JSArray, kind: str, interp: Any) -> JSObject:
    idx = 0
    it = JSObject(prototype=interp.object_prototype)

    def next_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        nonlocal idx
        res = JSObject(prototype=i.object_prototype)
        if idx >= len(arr._elements):
            res.define_own_property_value("value", UNDEFINED)
            res.define_own_property_value("done", True)
            return res
        if kind == "keys":
            val: Any = float(idx)
        elif kind == "entries":
            val = JSArray([float(idx), arr._elements[idx]], prototype=i.array_prototype)
        else:
            val = arr._elements[idx]
        idx += 1
        res.define_own_property_value("value", val)
        res.define_own_property_value("done", False)
        return res

    it.define_own_property_value("next", JSNativeFunction("next", next_fn, 0, interp.function_prototype), enumerable=False)
    it.define_own_property_value(SYM_ITERATOR, JSNativeFunction("[Symbol.iterator]", lambda t, a, i: t, 0, interp.function_prototype), enumerable=False)
    return it


def install_array_builtins(interp: Any) -> None:
    arr_proto = interp.array_prototype
    fn_proto = interp.function_prototype

    def _require_arr(t: Any, i: Any) -> JSArray:
        if isinstance(t, JSArray):
            return t
        raise make_js_error("TypeError", "Array.prototype method called on non-Array", i)

    def push_fn(t: Any, a: List[Any], i: Any) -> float:
        arr = _require_arr(t, i)
        arr._elements.extend(a)
        arr._sync_length()
        return float(len(arr._elements))

    def pop_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        if not arr._elements:
            return UNDEFINED
        val = arr._elements.pop()
        arr._sync_length()
        return val

    def shift_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        if not arr._elements:
            return UNDEFINED
        val = arr._elements.pop(0)
        arr._sync_length()
        return val

    def unshift_fn(t: Any, a: List[Any], i: Any) -> float:
        arr = _require_arr(t, i)
        arr._elements = list(a) + arr._elements
        arr._sync_length()
        return float(len(arr._elements))

    def slice_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        n = len(arr._elements)
        start = int(to_number(a[0], i)) if a and not is_undefined(a[0]) else 0
        end = int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else n
        if start < 0:
            start = max(n + start, 0)
        if end < 0:
            end = max(n + end, 0)
        return JSArray(arr._elements[start:end], prototype=arr_proto)

    def splice_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        n = len(arr._elements)
        if not a:
            return JSArray([], prototype=arr_proto)
        start = int(to_number(a[0], i))
        if start < 0:
            start = max(n + start, 0)
        else:
            start = min(start, n)
        if len(a) == 1:
            del_count = n - start
        else:
            del_count = max(0, min(int(to_number(a[1], i)), n - start))
        removed = arr._elements[start : start + del_count]
        items = a[2:]
        arr._elements[start : start + del_count] = items
        arr._sync_length()
        return JSArray(removed, prototype=arr_proto)

    def map_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        out = [cb.call(this_arg, [el, float(idx), arr], i) for idx, el in enumerate(list(arr._elements))]
        return JSArray(out, prototype=arr_proto)

    def filter_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        out = [el for idx, el in enumerate(list(arr._elements)) if to_boolean(cb.call(this_arg, [el, float(idx), arr], i))]
        return JSArray(out, prototype=arr_proto)

    def for_each_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        for idx, el in enumerate(list(arr._elements)):
            cb.call(this_arg, [el, float(idx), arr], i)
        return UNDEFINED

    def reduce_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        elems = list(arr._elements)
        if len(a) > 1:
            acc = a[1]
            start = 0
        else:
            if not elems:
                raise make_js_error("TypeError", "Reduce of empty array with no initial value", i)
            acc = elems[0]
            start = 1
        for idx in range(start, len(elems)):
            acc = cb.call(UNDEFINED, [acc, elems[idx], float(idx), arr], i)
        return acc

    def reduce_right_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        elems = list(arr._elements)
        if len(a) > 1:
            acc = a[1]
            start = len(elems) - 1
        else:
            if not elems:
                raise make_js_error("TypeError", "Reduce of empty array with no initial value", i)
            acc = elems[-1]
            start = len(elems) - 2
        for idx in range(start, -1, -1):
            acc = cb.call(UNDEFINED, [acc, elems[idx], float(idx), arr], i)
        return acc

    def find_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        for idx, el in enumerate(list(arr._elements)):
            if to_boolean(cb.call(this_arg, [el, float(idx), arr], i)):
                return el
        return UNDEFINED

    def find_index_fn(t: Any, a: List[Any], i: Any) -> float:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        for idx, el in enumerate(list(arr._elements)):
            if to_boolean(cb.call(this_arg, [el, float(idx), arr], i)):
                return float(idx)
        return -1.0

    def some_fn(t: Any, a: List[Any], i: Any) -> bool:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        return any(to_boolean(cb.call(this_arg, [el, float(idx), arr], i)) for idx, el in enumerate(list(arr._elements)))

    def every_fn(t: Any, a: List[Any], i: Any) -> bool:
        arr = _require_arr(t, i)
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        return all(to_boolean(cb.call(this_arg, [el, float(idx), arr], i)) for idx, el in enumerate(list(arr._elements)))

    def join_fn(t: Any, a: List[Any], i: Any) -> str:
        arr = _require_arr(t, i)
        sep = "," if not a or is_undefined(a[0]) else to_string(a[0], i)
        return sep.join("" if (el is UNDEFINED or el is None or el.__class__.__name__ == "_JSNullType") else to_string(el, i) for el in arr._elements)

    def sort_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        cmp_fn = a[0] if a and not is_undefined(a[0]) else None
        if cmp_fn is not None and not is_callable(cmp_fn):
            raise make_js_error("TypeError", "The comparison function must be either a function or undefined", i)

        def cmp(x: Any, y: Any) -> int:
            if is_undefined(x) and is_undefined(y):
                return 0
            if is_undefined(x):
                return 1
            if is_undefined(y):
                return -1
            if cmp_fn is not None:
                v = to_number(cmp_fn.call(UNDEFINED, [x, y], i), i)
                if v < 0:
                    return -1
                if v > 0:
                    return 1
                return 0
            sx, sy = to_string(x, i), to_string(y, i)
            return -1 if sx < sy else (1 if sx > sy else 0)

        arr._elements.sort(key=functools.cmp_to_key(cmp))
        return arr

    def flat_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        depth = int(to_number(a[0], i)) if a and not is_undefined(a[0]) else 1

        def flatten(items: List[Any], d: int) -> List[Any]:
            out: List[Any] = []
            for item in items:
                if d > 0 and isinstance(item, JSArray):
                    out.extend(flatten(item._elements, d - 1))
                else:
                    out.append(item)
            return out

        return JSArray(flatten(arr._elements, depth), prototype=arr_proto)

    def flat_map_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        mapped = map_fn(t, a, i)
        return flat_fn(mapped, [1.0], i)

    def concat_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        out = list(arr._elements)
        for item in a:
            if isinstance(item, JSArray):
                out.extend(item._elements)
            else:
                out.append(item)
        return JSArray(out, prototype=arr_proto)

    def includes_fn(t: Any, a: List[Any], i: Any) -> bool:
        arr = _require_arr(t, i)
        target = a[0] if a else UNDEFINED
        start = int(to_number(a[1], i)) if len(a) > 1 else 0
        if start < 0:
            start = max(len(arr._elements) + start, 0)
        return any(same_value_zero(el, target) for el in arr._elements[start:])

    def index_of_fn(t: Any, a: List[Any], i: Any) -> float:
        arr = _require_arr(t, i)
        target = a[0] if a else UNDEFINED
        start = int(to_number(a[1], i)) if len(a) > 1 else 0
        if start < 0:
            start = max(len(arr._elements) + start, 0)
        for idx in range(start, len(arr._elements)):
            if strict_equals(arr._elements[idx], target):
                return float(idx)
        return -1.0

    def last_index_of_fn(t: Any, a: List[Any], i: Any) -> float:
        arr = _require_arr(t, i)
        target = a[0] if a else UNDEFINED
        start = int(to_number(a[1], i)) if len(a) > 1 else len(arr._elements) - 1
        if start < 0:
            start = len(arr._elements) + start
        for idx in range(min(start, len(arr._elements) - 1), -1, -1):
            if strict_equals(arr._elements[idx], target):
                return float(idx)
        return -1.0

    def fill_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        val = a[0] if a else UNDEFINED
        n = len(arr._elements)
        start = int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else 0
        end = int(to_number(a[2], i)) if len(a) > 2 and not is_undefined(a[2]) else n
        if start < 0:
            start = max(n + start, 0)
        if end < 0:
            end = max(n + end, 0)
        for idx in range(start, min(end, n)):
            arr._elements[idx] = val
        return arr

    def at_fn(t: Any, a: List[Any], i: Any) -> Any:
        arr = _require_arr(t, i)
        idx = int(to_number(a[0] if a else 0, i))
        if idx < 0:
            idx += len(arr._elements)
        if 0 <= idx < len(arr._elements):
            return arr._elements[idx]
        return UNDEFINED

    def reverse_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        arr = _require_arr(t, i)
        arr._elements.reverse()
        return arr

    methods = {
        "push": (push_fn, 1),
        "pop": (pop_fn, 0),
        "shift": (shift_fn, 0),
        "unshift": (unshift_fn, 1),
        "slice": (slice_fn, 2),
        "splice": (splice_fn, 2),
        "map": (map_fn, 1),
        "filter": (filter_fn, 1),
        "forEach": (for_each_fn, 1),
        "reduce": (reduce_fn, 1),
        "reduceRight": (reduce_right_fn, 1),
        "find": (find_fn, 1),
        "findIndex": (find_index_fn, 1),
        "some": (some_fn, 1),
        "every": (every_fn, 1),
        "join": (join_fn, 1),
        "toString": (lambda t, a, i: join_fn(t, [], i), 0),
        "sort": (sort_fn, 1),
        "flat": (flat_fn, 0),
        "flatMap": (flat_map_fn, 1),
        "concat": (concat_fn, 1),
        "includes": (includes_fn, 1),
        "indexOf": (index_of_fn, 1),
        "lastIndexOf": (last_index_of_fn, 1),
        "fill": (fill_fn, 1),
        "at": (at_fn, 1),
        "reverse": (reverse_fn, 0),
        "keys": (lambda t, a, i: _make_array_iterator(_require_arr(t, i), "keys", i), 0),
        "values": (lambda t, a, i: _make_array_iterator(_require_arr(t, i), "values", i), 0),
        "entries": (lambda t, a, i: _make_array_iterator(_require_arr(t, i), "entries", i), 0),
    }
    for name, (fn, length) in methods.items():
        arr_proto.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)

    arr_proto.define_own_property_value(
        SYM_ITERATOR,
        JSNativeFunction("[Symbol.iterator]", lambda t, a, i: _make_array_iterator(_require_arr(t, i), "values", i), 0, fn_proto),
        enumerable=False,
    )

    def array_ctor_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        if len(a) == 1 and is_number(a[0]):
            n = float(a[0])
            if n < 0 or n != n or n % 1 != 0:
                raise make_js_error("RangeError", "Invalid array length", i)
            return JSArray([UNDEFINED] * int(n), prototype=arr_proto)
        return JSArray(list(a), prototype=arr_proto)

    arr_ctor = JSNativeFunction(
        "Array",
        array_ctor_fn,
        1,
        fn_proto,
        is_constructor=True,
        construct_fn=lambda a, i, nt: array_ctor_fn(None, a, i),
    )
    arr_ctor.define_own_property_value("prototype", arr_proto, writable=False, enumerable=False, configurable=False)
    arr_proto.define_own_property_value("constructor", arr_ctor, enumerable=False)

    def _is_js_array(t: Any, a: List[Any], i: Any) -> bool:
        if not a:
            return False
        from ..objects import JSProxy
        v = a[0]
        while isinstance(v, JSProxy):
            if getattr(v, "revoked", False):
                raise make_js_error("TypeError", "Cannot perform 'isArray' on a proxy that has been revoked", i)
            v = v.target
        return isinstance(v, JSArray)
    arr_ctor.define_own_property_value("isArray", JSNativeFunction("isArray", _is_js_array, 1, fn_proto), enumerable=False)
    arr_ctor.define_own_property_value("of", JSNativeFunction("of", lambda t, a, i: JSArray(list(a), prototype=arr_proto), 0, fn_proto), enumerable=False)

    def array_from(t: Any, a: List[Any], i: Any) -> JSArray:
        src = a[0] if a else UNDEFINED
        map_cb = a[1] if len(a) > 1 and not is_undefined(a[1]) else None
        this_arg = a[2] if len(a) > 2 else UNDEFINED
        items = i.iterate(src)
        if map_cb is not None:
            if not is_callable(map_cb):
                raise make_js_error("TypeError", "Array.from mapFn is not a function", i)
            items = [map_cb.call(this_arg, [el, float(idx)], i) for idx, el in enumerate(items)]
        return JSArray(items, prototype=arr_proto)

    arr_ctor.define_own_property_value("from", JSNativeFunction("from", array_from, 1, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("Array", arr_ctor, enumerable=False)
