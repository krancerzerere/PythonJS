"""Built-in Error hierarchy for PythonJS."""

from __future__ import annotations

from typing import Any, Dict

from ..conversions import to_string
from ..functions import JSNativeFunction
from ..objects import JSObject
from ..values import is_undefined


def install_error_builtins(interp: Any) -> Dict[str, JSObject]:
    """Install Error, TypeError, ReferenceError, SyntaxError, RangeError, URIError, EvalError."""
    prototypes: Dict[str, JSObject] = {}

    base_proto = JSObject(prototype=interp.object_prototype)
    base_proto.define_own_property_value("name", "Error")
    base_proto.define_own_property_value("message", "")
    base_proto.define_own_property_value(
        "toString",
        JSNativeFunction(
            "toString",
            lambda this_arg, args, i: (
                f"{to_string(this_arg.get('name', i), i)}: {to_string(this_arg.get('message', i), i)}"
                if to_string(this_arg.get("message", i), i)
                else to_string(this_arg.get("name", i), i)
            ),
            0,
            interp.function_prototype,
        ),
        writable=True,
        enumerable=False,
        configurable=True,
    )
    prototypes["Error"] = base_proto

    def make_error_ctor(err_name: str, proto: JSObject) -> JSNativeFunction:
        def call_fn(this_arg: Any, args: list[Any], i: Any) -> JSObject:
            obj = this_arg if isinstance(this_arg, JSObject) and this_arg is not interp.global_object else JSObject(prototype=proto)
            obj.prototype = proto
            msg = "" if not args or is_undefined(args[0]) else to_string(args[0], i)
            obj.define_own_property_value("name", err_name, writable=True, enumerable=False, configurable=True)
            obj.define_own_property_value("message", msg, writable=True, enumerable=False, configurable=True)
            frames = list(i.call_stack) if i else []
            stack = f"{err_name}: {msg}" if msg else err_name
            for f in reversed(frames):
                stack += f"\n    at {f}"
            obj.define_own_property_value("stack", stack, writable=True, enumerable=False, configurable=True)
            return obj

        def construct_fn(args: list[Any], i: Any, new_target: Any) -> JSObject:
            return call_fn(JSObject(prototype=proto), args, i)

        ctor = JSNativeFunction(err_name, call_fn, 1, interp.function_prototype, is_constructor=True, construct_fn=construct_fn)
        ctor.define_own_property_value("prototype", proto, writable=False, enumerable=False, configurable=False)
        proto.define_own_property_value("constructor", ctor, writable=True, enumerable=False, configurable=True)
        return ctor

    error_ctor = make_error_ctor("Error", base_proto)
    interp.global_object.define_own_property_value("Error", error_ctor, enumerable=False)

    for sub_name in ("TypeError", "ReferenceError", "SyntaxError", "RangeError", "URIError", "EvalError", "AggregateError"):
        sub_proto = JSObject(prototype=base_proto)
        sub_proto.define_own_property_value("name", sub_name)
        sub_proto.define_own_property_value("message", "")
        prototypes[sub_name] = sub_proto
        sub_ctor = make_error_ctor(sub_name, sub_proto)
        interp.global_object.define_own_property_value(sub_name, sub_ctor, enumerable=False)

    return prototypes
