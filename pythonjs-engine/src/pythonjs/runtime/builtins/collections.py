"""Built-in Map, Set, WeakMap, WeakSet, Symbol, BigInt, Proxy, and Reflect."""

from __future__ import annotations

import weakref
from typing import Any, List, Optional, Tuple

from ..conversions import is_callable, same_value_zero, to_boolean, to_number, to_property_key, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject, JSProxy
from ..values import (
    NULL,
    SYM_ASYNC_ITERATOR,
    SYM_HAS_INSTANCE,
    SYM_ITERATOR,
    SYM_TO_PRIMITIVE,
    SYM_TO_STRING_TAG,
    SYM_UNSCOPABLES,
    UNDEFINED,
    JSBigInt,
    JSSymbol,
    PropertyDescriptor,
    is_bigint,
    is_bool,
    is_null,
    is_number,
    is_string,
    is_symbol,
    is_undefined,
)


def _normalize_key(k: Any) -> Any:
    """Normalize -0.0 to +0.0 for SameValueZero hashing."""
    if is_number(k) and k == 0.0:
        return 0.0
    return k


class JSMap(JSObject):
    """JavaScript Map preserving insertion order with SameValueZero key equality."""

    def __init__(self, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._entries: List[Tuple[Any, Any]] = []

    def _find_idx(self, key: Any) -> int:
        for idx, (k, _) in enumerate(self._entries):
            if same_value_zero(k, key):
                return idx
        return -1

    def map_set(self, key: Any, val: Any) -> JSMap:
        key = _normalize_key(key)
        idx = self._find_idx(key)
        if idx >= 0:
            self._entries[idx] = (key, val)
        else:
            self._entries.append((key, val))
        return self

    def map_get(self, key: Any) -> Any:
        idx = self._find_idx(key)
        return self._entries[idx][1] if idx >= 0 else UNDEFINED

    def map_has(self, key: Any) -> bool:
        return self._find_idx(key) >= 0

    def map_delete(self, key: Any) -> bool:
        idx = self._find_idx(key)
        if idx >= 0:
            self._entries.pop(idx)
            return True
        return False

    def map_clear(self) -> None:
        self._entries.clear()


class JSSet(JSObject):
    """JavaScript Set preserving insertion order with SameValueZero equality."""

    def __init__(self, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._items: List[Any] = []

    def _find_idx(self, val: Any) -> int:
        for idx, v in enumerate(self._items):
            if same_value_zero(v, val):
                return idx
        return -1

    def set_add(self, val: Any) -> JSSet:
        val = _normalize_key(val)
        if self._find_idx(val) < 0:
            self._items.append(val)
        return self

    def set_has(self, val: Any) -> bool:
        return self._find_idx(val) >= 0

    def set_delete(self, val: Any) -> bool:
        idx = self._find_idx(val)
        if idx >= 0:
            self._items.pop(idx)
            return True
        return False

    def set_clear(self) -> None:
        self._items.clear()


class JSWeakMap(JSObject):
    """JavaScript WeakMap backed by Python weakref.WeakKeyDictionary."""

    def __init__(self, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._store: weakref.WeakKeyDictionary[JSObject, Any] = weakref.WeakKeyDictionary()


class JSWeakSet(JSObject):
    """JavaScript WeakSet backed by Python weakref.WeakSet."""

    def __init__(self, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._store: weakref.WeakSet[JSObject] = weakref.WeakSet()


def _make_list_iterator(items: List[Any], interp: Any) -> JSObject:
    idx = 0
    it = JSObject(prototype=interp.object_prototype)

    def next_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        nonlocal idx
        res = JSObject(prototype=i.object_prototype)
        if idx >= len(items):
            res.define_own_property_value("value", UNDEFINED)
            res.define_own_property_value("done", True)
            return res
        res.define_own_property_value("value", items[idx])
        res.define_own_property_value("done", False)
        idx += 1
        return res

    it.define_own_property_value("next", JSNativeFunction("next", next_fn, 0, interp.function_prototype), enumerable=False)
    it.define_own_property_value(SYM_ITERATOR, JSNativeFunction("[Symbol.iterator]", lambda t, a, i: t, 0, interp.function_prototype), enumerable=False)
    return it


def install_collection_builtins(interp: Any) -> None:
    fn_proto = interp.function_prototype

    # --- Symbol ---
    sym_proto = JSObject(prototype=interp.object_prototype)
    sym_proto.define_own_property_value(
        "toString",
        JSNativeFunction("toString", lambda t, a, i: repr(t) if is_symbol(t) else repr(t._primitive_value), 0, fn_proto),
        enumerable=False,
    )

    def sym_call(t: Any, a: List[Any], i: Any) -> JSSymbol:
        desc = None if not a or is_undefined(a[0]) else to_string(a[0], i)
        return JSSymbol(desc)

    sym_ctor = JSNativeFunction("Symbol", sym_call, 0, fn_proto, is_constructor=False)
    sym_ctor.define_own_property_value("prototype", sym_proto, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("for", JSNativeFunction("for", lambda t, a, i: JSSymbol.for_key(to_string(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)
    sym_ctor.define_own_property_value("keyFor", JSNativeFunction("keyFor", lambda t, a, i: JSSymbol.key_for(a[0]) if a and is_symbol(a[0]) and JSSymbol.key_for(a[0]) is not None else UNDEFINED, 1, fn_proto), enumerable=False)
    sym_ctor.define_own_property_value("iterator", SYM_ITERATOR, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("asyncIterator", SYM_ASYNC_ITERATOR, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("toStringTag", SYM_TO_STRING_TAG, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("unscopables", SYM_UNSCOPABLES, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("toPrimitive", SYM_TO_PRIMITIVE, writable=False, enumerable=False, configurable=False)
    sym_ctor.define_own_property_value("hasInstance", SYM_HAS_INSTANCE, writable=False, enumerable=False, configurable=False)
    interp.global_object.define_own_property_value("Symbol", sym_ctor, enumerable=False)

    # --- BigInt ---
    def bigint_call(t: Any, a: List[Any], i: Any) -> JSBigInt:
        if not a:
            raise make_js_error("TypeError", "Cannot convert undefined to a BigInt", i)
        v = a[0]
        if is_bigint(v):
            return v
        if is_bool(v):
            return JSBigInt(1 if v else 0)
        if is_number(v):
            f = float(v)
            if not f.is_integer():
                raise make_js_error("RangeError", "The number cannot be converted to a BigInt because it is not an integer", i)
            return JSBigInt(int(f))
        if is_string(v):
            s = v.strip() or "0"
            try:
                return JSBigInt(int(s, 0))
            except ValueError:
                raise make_js_error("SyntaxError", f"Cannot convert {v!r} to a BigInt", i)
        raise make_js_error("TypeError", "Cannot convert value to a BigInt", i)

    interp.bigint_prototype.define_own_property_value(
        "toString",
        JSNativeFunction("toString", lambda t, a, i: str((t if is_bigint(t) else t._primitive_value).value), 0, fn_proto),
        enumerable=False,
    )
    interp.bigint_prototype.define_own_property_value(
        "valueOf",
        JSNativeFunction("valueOf", lambda t, a, i: t if is_bigint(t) else t._primitive_value, 0, fn_proto),
        enumerable=False,
    )
    bigint_ctor = JSNativeFunction("BigInt", bigint_call, 1, fn_proto, is_constructor=False)
    bigint_ctor.define_own_property_value("prototype", interp.bigint_prototype, writable=False, enumerable=False, configurable=False)
    interp.global_object.define_own_property_value("BigInt", bigint_ctor, enumerable=False)

    # --- Map ---
    map_proto = JSObject(prototype=interp.object_prototype)
    map_proto.define_own_property_value(SYM_TO_STRING_TAG, "Map", writable=False, enumerable=False, configurable=True)
    map_proto.define_own_property("size", PropertyDescriptor(getter=JSNativeFunction("get size", lambda t, a, i: float(len(t._entries)), 0, fn_proto), enumerable=False, configurable=True, is_accessor=True))
    map_proto.define_own_property_value("set", JSNativeFunction("set", lambda t, a, i: t.map_set(a[0] if a else UNDEFINED, a[1] if len(a) > 1 else UNDEFINED), 2, fn_proto), enumerable=False)
    map_proto.define_own_property_value("get", JSNativeFunction("get", lambda t, a, i: t.map_get(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    map_proto.define_own_property_value("has", JSNativeFunction("has", lambda t, a, i: t.map_has(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    map_proto.define_own_property_value("delete", JSNativeFunction("delete", lambda t, a, i: t.map_delete(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    map_proto.define_own_property_value("clear", JSNativeFunction("clear", lambda t, a, i: t.map_clear() or UNDEFINED, 0, fn_proto), enumerable=False)
    map_proto.define_own_property_value("keys", JSNativeFunction("keys", lambda t, a, i: _make_list_iterator([k for k, _ in t._entries], i), 0, fn_proto), enumerable=False)
    map_proto.define_own_property_value("values", JSNativeFunction("values", lambda t, a, i: _make_list_iterator([v for _, v in t._entries], i), 0, fn_proto), enumerable=False)
    map_proto.define_own_property_value("entries", JSNativeFunction("entries", lambda t, a, i: _make_list_iterator([JSArray([k, v], prototype=i.array_prototype) for k, v in t._entries], i), 0, fn_proto), enumerable=False)
    map_proto.define_own_property_value(SYM_ITERATOR, map_proto.get("entries", interp), enumerable=False)

    def map_for_each(t: Any, a: List[Any], i: Any) -> Any:
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        for k, v in list(t._entries):
            cb.call(this_arg, [v, k, t], i)
        return UNDEFINED

    map_proto.define_own_property_value("forEach", JSNativeFunction("forEach", map_for_each, 1, fn_proto), enumerable=False)

    def map_construct(a: List[Any], i: Any, nt: Any) -> JSMap:
        m = JSMap(prototype=map_proto)
        if a and not is_undefined(a[0]) and not is_null(a[0]):
            for entry in i.iterate(a[0]):
                if not isinstance(entry, JSObject):
                    raise make_js_error("TypeError", "Iterator value is not an entry object", i)
                m.map_set(entry.get("0", i), entry.get("1", i))
        return m

    map_ctor = JSNativeFunction("Map", lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor Map requires 'new'", i)), 0, fn_proto, is_constructor=True, construct_fn=map_construct)
    map_ctor.define_own_property_value("prototype", map_proto, writable=False, enumerable=False, configurable=False)
    map_proto.define_own_property_value("constructor", map_ctor, enumerable=False)
    interp.global_object.define_own_property_value("Map", map_ctor, enumerable=False)

    # --- Set ---
    set_proto = JSObject(prototype=interp.object_prototype)
    set_proto.define_own_property_value(SYM_TO_STRING_TAG, "Set", writable=False, enumerable=False, configurable=True)
    set_proto.define_own_property("size", PropertyDescriptor(getter=JSNativeFunction("get size", lambda t, a, i: float(len(t._items)), 0, fn_proto), enumerable=False, configurable=True, is_accessor=True))
    set_proto.define_own_property_value("add", JSNativeFunction("add", lambda t, a, i: t.set_add(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    set_proto.define_own_property_value("has", JSNativeFunction("has", lambda t, a, i: t.set_has(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    set_proto.define_own_property_value("delete", JSNativeFunction("delete", lambda t, a, i: t.set_delete(a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    set_proto.define_own_property_value("clear", JSNativeFunction("clear", lambda t, a, i: t.set_clear() or UNDEFINED, 0, fn_proto), enumerable=False)
    set_proto.define_own_property_value("values", JSNativeFunction("values", lambda t, a, i: _make_list_iterator(list(t._items), i), 0, fn_proto), enumerable=False)
    set_proto.define_own_property_value("keys", set_proto.get("values", interp), enumerable=False)
    set_proto.define_own_property_value("entries", JSNativeFunction("entries", lambda t, a, i: _make_list_iterator([JSArray([v, v], prototype=i.array_prototype) for v in t._items], i), 0, fn_proto), enumerable=False)
    set_proto.define_own_property_value(SYM_ITERATOR, set_proto.get("values", interp), enumerable=False)

    def set_for_each(t: Any, a: List[Any], i: Any) -> Any:
        cb = a[0] if a else UNDEFINED
        this_arg = a[1] if len(a) > 1 else UNDEFINED
        if not is_callable(cb):
            raise make_js_error("TypeError", "Callback must be a function", i)
        for v in list(t._items):
            cb.call(this_arg, [v, v, t], i)
        return UNDEFINED

    set_proto.define_own_property_value("forEach", JSNativeFunction("forEach", set_for_each, 1, fn_proto), enumerable=False)

    def set_construct(a: List[Any], i: Any, nt: Any) -> JSSet:
        s = JSSet(prototype=set_proto)
        if a and not is_undefined(a[0]) and not is_null(a[0]):
            for item in i.iterate(a[0]):
                s.set_add(item)
        return s

    set_ctor = JSNativeFunction("Set", lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor Set requires 'new'", i)), 0, fn_proto, is_constructor=True, construct_fn=set_construct)
    set_ctor.define_own_property_value("prototype", set_proto, writable=False, enumerable=False, configurable=False)
    set_proto.define_own_property_value("constructor", set_ctor, enumerable=False)
    interp.global_object.define_own_property_value("Set", set_ctor, enumerable=False)

    # --- WeakMap ---
    wm_proto = JSObject(prototype=interp.object_prototype)
    wm_proto.define_own_property_value("set", JSNativeFunction("set", lambda t, a, i: (t._store.__setitem__(a[0], a[1] if len(a) > 1 else UNDEFINED) or t) if isinstance(a[0], JSObject) else (_ for _ in ()).throw(make_js_error("TypeError", "Invalid value used as weak map key", i)), 2, fn_proto), enumerable=False)
    wm_proto.define_own_property_value("get", JSNativeFunction("get", lambda t, a, i: t._store.get(a[0], UNDEFINED) if a and isinstance(a[0], JSObject) else UNDEFINED, 1, fn_proto), enumerable=False)
    wm_proto.define_own_property_value("has", JSNativeFunction("has", lambda t, a, i: bool(a and isinstance(a[0], JSObject) and a[0] in t._store), 1, fn_proto), enumerable=False)
    wm_proto.define_own_property_value("delete", JSNativeFunction("delete", lambda t, a, i: bool(a and isinstance(a[0], JSObject) and t._store.pop(a[0], None) is not None), 1, fn_proto), enumerable=False)

    def wm_construct(a: List[Any], i: Any, nt: Any) -> JSWeakMap:
        wm = JSWeakMap(prototype=wm_proto)
        if a and not is_undefined(a[0]) and not is_null(a[0]):
            for entry in i.iterate(a[0]):
                k, v = entry.get("0", i), entry.get("1", i)
                if not isinstance(k, JSObject):
                    raise make_js_error("TypeError", "Invalid value used as weak map key", i)
                wm._store[k] = v
        return wm

    wm_ctor = JSNativeFunction("WeakMap", lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor WeakMap requires 'new'", i)), 0, fn_proto, is_constructor=True, construct_fn=wm_construct)
    wm_ctor.define_own_property_value("prototype", wm_proto, writable=False, enumerable=False, configurable=False)
    interp.global_object.define_own_property_value("WeakMap", wm_ctor, enumerable=False)

    # --- WeakSet ---
    ws_proto = JSObject(prototype=interp.object_prototype)
    ws_proto.define_own_property_value("add", JSNativeFunction("add", lambda t, a, i: (t._store.add(a[0]) or t) if a and isinstance(a[0], JSObject) else (_ for _ in ()).throw(make_js_error("TypeError", "Invalid value used in weak set", i)), 1, fn_proto), enumerable=False)
    ws_proto.define_own_property_value("has", JSNativeFunction("has", lambda t, a, i: bool(a and isinstance(a[0], JSObject) and a[0] in t._store), 1, fn_proto), enumerable=False)
    ws_proto.define_own_property_value("delete", JSNativeFunction("delete", lambda t, a, i: (t._store.discard(a[0]) is None and True) if a and isinstance(a[0], JSObject) and a[0] in t._store else False, 1, fn_proto), enumerable=False)

    def ws_construct(a: List[Any], i: Any, nt: Any) -> JSWeakSet:
        ws = JSWeakSet(prototype=ws_proto)
        if a and not is_undefined(a[0]) and not is_null(a[0]):
            for item in i.iterate(a[0]):
                if not isinstance(item, JSObject):
                    raise make_js_error("TypeError", "Invalid value used in weak set", i)
                ws._store.add(item)
        return ws

    ws_ctor = JSNativeFunction("WeakSet", lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor WeakSet requires 'new'", i)), 0, fn_proto, is_constructor=True, construct_fn=ws_construct)
    ws_ctor.define_own_property_value("prototype", ws_proto, writable=False, enumerable=False, configurable=False)
    interp.global_object.define_own_property_value("WeakSet", ws_ctor, enumerable=False)

    # --- Proxy ---
    def proxy_construct(a: List[Any], i: Any, nt: Any) -> JSProxy:
        if len(a) < 2 or not isinstance(a[0], JSObject) or not isinstance(a[1], JSObject):
            raise make_js_error("TypeError", "Cannot create proxy with a non-object as target or handler", i)
        return JSProxy(a[0], a[1])

    proxy_ctor = JSNativeFunction("Proxy", lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor Proxy requires 'new'", i)), 2, fn_proto, is_constructor=True, construct_fn=proxy_construct)
    interp.global_object.define_own_property_value("Proxy", proxy_ctor, enumerable=False)

    # --- Reflect ---
    reflect_obj = JSObject(prototype=interp.object_prototype)
    reflect_methods = {
        "get": (lambda t, a, i: a[0].get(to_property_key(a[1], i), i, a[2] if len(a) > 2 else a[0]), 2),
        "set": (lambda t, a, i: a[0].set(to_property_key(a[1], i), a[2] if len(a) > 2 else UNDEFINED, i, a[3] if len(a) > 3 else a[0]), 3),
        "has": (lambda t, a, i: a[0].has_property(to_property_key(a[1], i)), 2),
        "deleteProperty": (lambda t, a, i: a[0].delete_property(to_property_key(a[1], i)), 2),
        "ownKeys": (lambda t, a, i: JSArray(a[0].own_keys(include_symbols=True, enumerable_only=False), prototype=i.array_prototype), 1),
        "apply": (lambda t, a, i: a[0].call(a[1], a[2]._elements if isinstance(a[2], JSArray) else i.iterate(a[2]), i), 3),
        "construct": (lambda t, a, i: a[0].construct(a[1]._elements if isinstance(a[1], JSArray) else i.iterate(a[1]), i, a[2] if len(a) > 2 else a[0]), 2),
        "getPrototypeOf": (lambda t, a, i: a[0].prototype if a[0].prototype is not None else NULL, 1),
        "setPrototypeOf": (lambda t, a, i: (setattr(a[0], "prototype", None if is_null(a[1]) else a[1]) or True) if a[0].extensible else False, 2),
        "isExtensible": (lambda t, a, i: a[0].extensible, 1),
        "preventExtensions": (lambda t, a, i: setattr(a[0], "extensible", False) or True, 1),
    }
    for name, (fn, length) in reflect_methods.items():
        reflect_obj.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)
    interp.global_object.define_own_property_value("Reflect", reflect_obj, enumerable=False)
