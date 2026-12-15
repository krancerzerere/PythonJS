"""Built-in Object constructor and Object.prototype methods."""

from __future__ import annotations

from typing import Any, List

from ..conversions import is_callable, is_object, same_value, to_boolean, to_property_key, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import NULL, SYM_TO_STRING_TAG, UNDEFINED, JSSymbol, PropertyDescriptor, is_null, is_nullish, is_undefined


def _to_obj(val: Any, interp: Any) -> JSObject:
    if is_nullish(val):
        raise make_js_error("TypeError", "Cannot convert undefined or null to object", interp)
    if isinstance(val, JSObject):
        return val
    return interp.box_primitive(val)


def install_object_builtins(interp: Any) -> None:
    obj_proto = interp.object_prototype
    fn_proto = interp.function_prototype

    def obj_to_string(this_arg: Any, args: List[Any], i: Any) -> str:
        if is_undefined(this_arg):
            return "[object Undefined]"
        if is_null(this_arg):
            return "[object Null]"
        if isinstance(this_arg, JSArray):
            return "[object Array]"
        if is_callable(this_arg):
            return "[object Function]"
        if isinstance(this_arg, JSObject):
            tag = this_arg.get(SYM_TO_STRING_TAG, i)
            if isinstance(tag, str):
                return f"[object {tag}]"
            return "[object Object]"
        if isinstance(this_arg, bool):
            return "[object Boolean]"
        if isinstance(this_arg, (int, float)):
            return "[object Number]"
        if isinstance(this_arg, str):
            return "[object String]"
        return "[object Object]"

    obj_proto.define_own_property_value("toString", JSNativeFunction("toString", obj_to_string, 0, fn_proto), enumerable=False)
    obj_proto.define_own_property_value("valueOf", JSNativeFunction("valueOf", lambda t, a, i: t, 0, fn_proto), enumerable=False)
    obj_proto.define_own_property_value(
        "hasOwnProperty",
        JSNativeFunction(
            "hasOwnProperty",
            lambda t, a, i: _to_obj(t, i).has_own_property(to_property_key(a[0] if a else UNDEFINED, i)),
            1,
            fn_proto,
        ),
        enumerable=False,
    )
    def _prop_is_enum(t: Any, a: List[Any], i: Any) -> bool:
        obj = _to_obj(t, i)
        key = to_property_key(a[0] if a else UNDEFINED, i)
        d = obj.get_own_property_descriptor(key)
        return bool(d is not None and d.enumerable)
    obj_proto.define_own_property_value(
        "propertyIsEnumerable",
        JSNativeFunction("propertyIsEnumerable", _prop_is_enum, 1, fn_proto),
        enumerable=False,
    )

    def object_ctor_fn(this_arg: Any, args: List[Any], i: Any) -> JSObject:
        if not args or is_nullish(args[0]):
            return JSObject(prototype=obj_proto)
        return _to_obj(args[0], i)

    object_ctor = JSNativeFunction(
        "Object",
        object_ctor_fn,
        1,
        fn_proto,
        is_constructor=True,
        construct_fn=lambda a, i, nt: object_ctor_fn(None, a, i),
    )
    object_ctor.define_own_property_value("prototype", obj_proto, writable=False, enumerable=False, configurable=False)
    obj_proto.define_own_property_value("constructor", object_ctor, enumerable=False)

    def keys_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        o = _to_obj(a[0] if a else UNDEFINED, i)
        keys = [k for k in o.own_keys(include_symbols=False, enumerable_only=True)]
        return JSArray(keys, prototype=i.array_prototype)

    def values_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        o = _to_obj(a[0] if a else UNDEFINED, i)
        vals = [o.get(k, i) for k in o.own_keys(include_symbols=False, enumerable_only=True)]
        return JSArray(vals, prototype=i.array_prototype)

    def entries_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        o = _to_obj(a[0] if a else UNDEFINED, i)
        pairs = [
            JSArray([k, o.get(k, i)], prototype=i.array_prototype)
            for k in o.own_keys(include_symbols=False, enumerable_only=True)
        ]
        return JSArray(pairs, prototype=i.array_prototype)

    def assign_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        target = _to_obj(a[0] if a else UNDEFINED, i)
        for src in a[1:]:
            if is_nullish(src):
                continue
            src_obj = _to_obj(src, i)
            for k in src_obj.own_keys(include_symbols=True, enumerable_only=True):
                target.set(k, src_obj.get(k, i), i, strict=True)
        return target

    def create_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        proto = a[0] if a else UNDEFINED
        if not is_null(proto) and not isinstance(proto, JSObject):
            raise make_js_error("TypeError", "Object prototype may only be an Object or null", i)
        obj = JSObject(prototype=None if is_null(proto) else proto)
        if len(a) > 1 and not is_undefined(a[1]):
            props_obj = _to_obj(a[1], i)
            for k in props_obj.own_keys(include_symbols=True, enumerable_only=True):
                desc_obj = _to_obj(props_obj.get(k, i), i)
                _define_from_desc_obj(obj, k, desc_obj, i)
        return obj

    def _define_from_desc_obj(target: JSObject, key: Any, desc_obj: JSObject, i: Any) -> None:
        has_get = desc_obj.has_property("get")
        has_set = desc_obj.has_property("set")
        if has_get or has_set:
            getter = desc_obj.get("get", i) if has_get else UNDEFINED
            setter = desc_obj.get("set", i) if has_set else UNDEFINED
            desc = PropertyDescriptor(
                getter=None if is_undefined(getter) else getter,
                setter=None if is_undefined(setter) else setter,
                enumerable=to_boolean(desc_obj.get("enumerable", i)) if desc_obj.has_property("enumerable") else False,
                configurable=to_boolean(desc_obj.get("configurable", i)) if desc_obj.has_property("configurable") else False,
                is_accessor=True,
            )
        else:
            existing = target.get_own_property_descriptor(key)
            val = desc_obj.get("value", i) if desc_obj.has_property("value") else (existing.value if existing else UNDEFINED)
            writable = to_boolean(desc_obj.get("writable", i)) if desc_obj.has_property("writable") else (existing.writable if existing else False)
            enumerable = to_boolean(desc_obj.get("enumerable", i)) if desc_obj.has_property("enumerable") else (existing.enumerable if existing else False)
            configurable = to_boolean(desc_obj.get("configurable", i)) if desc_obj.has_property("configurable") else (existing.configurable if existing else False)
            desc = PropertyDescriptor(value=val, writable=writable, enumerable=enumerable, configurable=configurable, is_accessor=False)
        if not target.define_own_property(key, desc, i):
            raise make_js_error("TypeError", f"Cannot redefine property: {key!r}", i)

    def define_property_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        target = a[0] if a else UNDEFINED
        if not isinstance(target, JSObject):
            raise make_js_error("TypeError", "Object.defineProperty called on non-object", i)
        key = to_property_key(a[1] if len(a) > 1 else UNDEFINED, i)
        desc_obj = a[2] if len(a) > 2 else UNDEFINED
        if not isinstance(desc_obj, JSObject):
            raise make_js_error("TypeError", "Property description must be an object", i)
        _define_from_desc_obj(target, key, desc_obj, i)
        return target

    def get_own_prop_desc_fn(t: Any, a: List[Any], i: Any) -> Any:
        target = _to_obj(a[0] if a else UNDEFINED, i)
        key = to_property_key(a[1] if len(a) > 1 else UNDEFINED, i)
        desc = target.get_own_property_descriptor(key)
        if desc is None:
            return UNDEFINED
        out = JSObject(prototype=obj_proto)
        if desc.is_accessor:
            out.define_own_property_value("get", desc.getter if desc.getter is not None else UNDEFINED)
            out.define_own_property_value("set", desc.setter if desc.setter is not None else UNDEFINED)
        else:
            out.define_own_property_value("value", desc.value)
            out.define_own_property_value("writable", desc.writable)
        out.define_own_property_value("enumerable", desc.enumerable)
        out.define_own_property_value("configurable", desc.configurable)
        return out

    def define_properties_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        target = a[0] if a else UNDEFINED
        if not isinstance(target, JSObject):
            raise make_js_error("TypeError", "Object.defineProperties called on non-object", i)
        props_obj = _to_obj(a[1] if len(a) > 1 else UNDEFINED, i)
        for k in props_obj.own_keys(include_symbols=True, enumerable_only=True):
            desc_obj = props_obj.get(k, i)
            if not isinstance(desc_obj, JSObject):
                raise make_js_error("TypeError", "Property description must be an object", i)
            _define_from_desc_obj(target, k, desc_obj, i)
        return target

    def get_own_prop_descs_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        target = _to_obj(a[0] if a else UNDEFINED, i)
        out = JSObject(prototype=obj_proto)
        for k in target.own_keys(include_symbols=True, enumerable_only=False):
            d_obj = get_own_prop_desc_fn(None, [target, k], i)
            if not is_undefined(d_obj):
                out.define_own_property_value(k, d_obj)
        return out

    def freeze_fn(t: Any, a: List[Any], i: Any) -> Any:
        target = a[0] if a else UNDEFINED
        if not isinstance(target, JSObject):
            return target
        target.extensible = False
        for desc in target.properties.values():
            desc.configurable = False
            if desc.is_data():
                desc.writable = False
        return target

    def seal_fn(t: Any, a: List[Any], i: Any) -> Any:
        target = a[0] if a else UNDEFINED
        if not isinstance(target, JSObject):
            return target
        target.extensible = False
        for desc in target.properties.values():
            desc.configurable = False
        return target

    def from_entries_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        out = JSObject(prototype=obj_proto)
        iterable = a[0] if a else UNDEFINED
        for item in i.iterate(iterable):
            if not isinstance(item, JSObject):
                raise make_js_error("TypeError", "Iterator value is not an entry object", i)
            k = to_property_key(item.get("0", i), i)
            v = item.get("1", i)
            out.define_own_property_value(k, v)
        return out

    def get_proto_fn(t: Any, a: List[Any], i: Any) -> Any:
        o = _to_obj(a[0] if a else UNDEFINED, i)
        return o.prototype if o.prototype is not None else NULL

    def set_proto_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        o = _to_obj(a[0] if a else UNDEFINED, i)
        proto = a[1] if len(a) > 1 else UNDEFINED
        if not is_null(proto) and not isinstance(proto, JSObject):
            raise make_js_error("TypeError", "Object prototype may only be an Object or null", i)
        new_proto = None if is_null(proto) else proto
        if o.prototype is new_proto:
            return o
        if not o.extensible:
            raise make_js_error("TypeError", "Object is not extensible", i)
        cur = new_proto
        while cur is not None:
            if cur is o:
                raise make_js_error("TypeError", "Cyclic __proto__ value", i)
            cur = cur.prototype
        o.prototype = new_proto
        return o

    static_methods = {
        "keys": (keys_fn, 1),
        "values": (values_fn, 1),
        "entries": (entries_fn, 1),
        "assign": (assign_fn, 2),
        "create": (create_fn, 2),
        "defineProperty": (define_property_fn, 3),
        "defineProperties": (define_properties_fn, 2),
        "getOwnPropertyDescriptors": (get_own_prop_descs_fn, 1),
        "getOwnPropertyDescriptor": (get_own_prop_desc_fn, 2),
        "getOwnPropertyNames": (lambda t, a, i: JSArray([k for k in _to_obj(a[0] if a else UNDEFINED, i).own_keys(include_symbols=False, enumerable_only=False) if isinstance(k, str)], prototype=i.array_prototype), 1),
        "getOwnPropertySymbols": (lambda t, a, i: JSArray([k for k in _to_obj(a[0] if a else UNDEFINED, i).own_keys(include_symbols=True, enumerable_only=False) if isinstance(k, JSSymbol)], prototype=i.array_prototype), 1),
        "freeze": (freeze_fn, 1),
        "isFrozen": (lambda t, a, i: (not a[0].extensible and all(not d.configurable and (d.is_accessor or not d.writable) for d in a[0].properties.values())) if a and isinstance(a[0], JSObject) else True, 1),
        "seal": (seal_fn, 1),
        "isSealed": (lambda t, a, i: (not a[0].extensible and all(not d.configurable for d in a[0].properties.values())) if a and isinstance(a[0], JSObject) else True, 1),
        "preventExtensions": (lambda t, a, i: (setattr(a[0], "extensible", False) or a[0]) if a and isinstance(a[0], JSObject) else (a[0] if a else UNDEFINED), 1),
        "isExtensible": (lambda t, a, i: a[0].extensible if a and isinstance(a[0], JSObject) else False, 1),
        "is": (lambda t, a, i: same_value(a[0] if len(a) > 0 else UNDEFINED, a[1] if len(a) > 1 else UNDEFINED), 2),
        "fromEntries": (from_entries_fn, 1),
        "hasOwn": (lambda t, a, i: _to_obj(a[0] if a else UNDEFINED, i).has_own_property(to_property_key(a[1] if len(a) > 1 else UNDEFINED, i)), 2),
        "getPrototypeOf": (get_proto_fn, 1),
        "setPrototypeOf": (set_proto_fn, 2),
    }
    for name, (fn, length) in static_methods.items():
        object_ctor.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("Object", object_ctor, enumerable=False)
