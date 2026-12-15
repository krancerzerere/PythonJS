"""Built-in JSON object (JSON.parse and JSON.stringify)."""

from __future__ import annotations

import json
import math
from typing import Any, List, Optional, Set

from ..conversions import is_callable, to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import (
    NULL,
    SYM_TO_STRING_TAG,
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


def _py_to_js(val: Any, interp: Any) -> Any:
    if val is None:
        return NULL
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return JSArray([_py_to_js(x, interp) for x in val], prototype=interp.array_prototype)
    if isinstance(val, dict):
        obj = JSObject(prototype=interp.object_prototype)
        for k, v in val.items():
            obj.define_own_property_value(str(k), _py_to_js(v, interp))
        return obj
    return UNDEFINED


def _apply_reviver(holder: JSObject, name: str, reviver: Any, interp: Any) -> Any:
    val = holder.get(name, interp)
    if isinstance(val, JSArray):
        for idx in range(len(val._elements)):
            new_el = _apply_reviver(val, str(idx), reviver, interp)
            if is_undefined(new_el):
                val.delete_property(str(idx))
            else:
                val.set(str(idx), new_el, interp)
    elif isinstance(val, JSObject):
        for k in list(val.own_keys(include_symbols=False, enumerable_only=True)):
            new_v = _apply_reviver(val, str(k), reviver, interp)
            if is_undefined(new_v):
                val.delete_property(k)
            else:
                val.set(k, new_v, interp)
    return reviver.call(holder, [name, val], interp)


def install_json_builtins(interp: Any) -> None:
    json_obj = JSObject(prototype=interp.object_prototype)
    fn_proto = interp.function_prototype
    json_obj.define_own_property_value(SYM_TO_STRING_TAG, "JSON", writable=False, enumerable=False, configurable=True)

    def parse_fn(t: Any, a: List[Any], i: Any) -> Any:
        text = to_string(a[0] if a else UNDEFINED, i)
        try:
            py_val = json.loads(text)
        except json.JSONDecodeError as exc:
            raise make_js_error("SyntaxError", f"JSON.parse: {exc}", i)
        js_val = _py_to_js(py_val, i)
        reviver = a[1] if len(a) > 1 else UNDEFINED
        if is_callable(reviver):
            root = JSObject(prototype=i.object_prototype)
            root.define_own_property_value("", js_val)
            return _apply_reviver(root, "", reviver, i)
        return js_val

    def stringify_fn(t: Any, a: List[Any], i: Any) -> Any:
        value = a[0] if a else UNDEFINED
        replacer = a[1] if len(a) > 1 else UNDEFINED
        space_arg = a[2] if len(a) > 2 else UNDEFINED

        indent: Optional[str] = None
        if is_number(space_arg):
            n = max(0, min(10, int(to_number(space_arg, i))))
            if n > 0:
                indent = " " * n
        elif is_string(space_arg) and space_arg != "":
            indent = space_arg[:10]

        prop_list: Optional[List[str]] = None
        replacer_fn = replacer if is_callable(replacer) else None
        if isinstance(replacer, JSArray):
            prop_list = [to_string(x, i) for x in replacer._elements]

        seen: Set[int] = set()

        def serialize(holder: Optional[JSObject], key: str, val: Any, level: int) -> Optional[str]:
            if isinstance(val, JSObject):
                to_json = val.get("toJSON", i)
                if is_callable(to_json):
                    val = to_json.call(val, [key], i)
            if replacer_fn is not None and holder is not None:
                val = replacer_fn.call(holder, [key, val], i)

            if is_undefined(val) or is_symbol(val) or is_callable(val):
                return None
            if is_null(val):
                return "null"
            if is_bool(val):
                return "true" if val else "false"
            if is_number(val):
                f = float(val)
                if math.isnan(f) or math.isinf(f):
                    return "null"
                return json.dumps(int(f) if f.is_integer() and abs(f) < 1e21 else f)
            if is_string(val):
                return json.dumps(val, ensure_ascii=False)
            if is_bigint(val):
                raise make_js_error("TypeError", "Do not know how to serialize a BigInt", i)

            if isinstance(val, JSObject):
                if id(val) in seen:
                    raise make_js_error("TypeError", "Converting circular structure to JSON", i)
                seen.add(id(val))
                try:
                    if isinstance(val, JSArray):
                        parts: List[str] = []
                        for idx, el in enumerate(val._elements):
                            s_el = serialize(val, str(idx), el, level + 1)
                            parts.append(s_el if s_el is not None else "null")
                        if not parts:
                            return "[]"
                        if indent is not None:
                            pad = indent * (level + 1)
                            close_pad = indent * level
                            return "[\n" + ",\n".join(f"{pad}{p}" for p in parts) + f"\n{close_pad}]"
                        return "[" + ",".join(parts) + "]"
                    else:
                        keys = prop_list if prop_list is not None else [str(k) for k in val.own_keys(include_symbols=False, enumerable_only=True)]
                        items: List[str] = []
                        for k in keys:
                            s_val = serialize(val, k, val.get(k, i), level + 1)
                            if s_val is not None:
                                sep = ": " if indent is not None else ":"
                                items.append(f"{json.dumps(k, ensure_ascii=False)}{sep}{s_val}")
                        if not items:
                            return "{}"
                        if indent is not None:
                            pad = indent * (level + 1)
                            close_pad = indent * level
                            return "{\n" + ",\n".join(f"{pad}{it}" for it in items) + f"\n{close_pad}}}"
                        return "{" + ",".join(items) + "}"
                finally:
                    seen.discard(id(val))
            return None

        wrapper = JSObject(prototype=i.object_prototype)
        wrapper.define_own_property_value("", value)
        res = serialize(wrapper, "", value, 0)
        return UNDEFINED if res is None else res

    json_obj.define_own_property_value("parse", JSNativeFunction("parse", parse_fn, 2, fn_proto), enumerable=False)
    json_obj.define_own_property_value("stringify", JSNativeFunction("stringify", stringify_fn, 3, fn_proto), enumerable=False)
    interp.global_object.define_own_property_value("JSON", json_obj, enumerable=False)
