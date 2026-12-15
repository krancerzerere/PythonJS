"""JavaScript Object system, property descriptors, prototype chain, Arrays, and Proxies."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .conversions import is_callable, to_number, to_property_key, to_string
from .errors import make_js_error
from .values import NULL, UNDEFINED, JSSymbol, PropertyDescriptor, PropertyKey, is_null, is_undefined


class JSObject:
    """Base JavaScript Object with ECMAScript property descriptors and prototype chain."""

    def __init__(self, prototype: Optional[JSObject] = None) -> None:
        self.prototype: Optional[JSObject] = prototype
        self.properties: Dict[PropertyKey, PropertyDescriptor] = {}
        self.extensible: bool = True
        self._private_slots: Dict[int, Dict[str, Any]] = {}
        self.is_callable: bool = False

    def get_own_property_descriptor(self, key: PropertyKey) -> Optional[PropertyDescriptor]:
        return self.properties.get(key)

    def has_own_property(self, key: PropertyKey) -> bool:
        return key in self.properties

    def has_property(self, key: PropertyKey) -> bool:
        cur: Optional[JSObject] = self
        while cur is not None:
            if key in cur.properties:
                return True
            cur = cur.prototype
        return False

    def define_own_property(
        self,
        key: PropertyKey,
        desc: PropertyDescriptor,
        interpreter: Optional[Any] = None,
    ) -> bool:
        existing = self.properties.get(key)
        if existing is None:
            if not self.extensible:
                return False
            self.properties[key] = desc
            return True
        if not existing.configurable:
            if desc.configurable:
                return False
            if desc.enumerable != existing.enumerable:
                return False
            if existing.is_accessor != desc.is_accessor:
                return False
            if existing.is_data() and not existing.writable:
                if desc.writable:
                    return False
                if desc.value is not existing.value:
                    return False
        self.properties[key] = desc
        return True

    def define_own_property_value(
        self,
        key: PropertyKey,
        value: Any,
        writable: bool = True,
        enumerable: bool = True,
        configurable: bool = True,
    ) -> None:
        self.properties[key] = PropertyDescriptor(
            value=value,
            writable=writable,
            enumerable=enumerable,
            configurable=configurable,
            is_accessor=False,
        )

    def get(
        self,
        key: PropertyKey,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
    ) -> Any:
        if receiver is None:
            receiver = self
        cur: Optional[JSObject] = self
        while cur is not None:
            desc = cur.properties.get(key)
            if desc is not None:
                if desc.is_accessor:
                    if desc.getter is None or is_undefined(desc.getter):
                        return UNDEFINED
                    return desc.getter.call(receiver, [], interpreter)
                return desc.value
            cur = cur.prototype
        return UNDEFINED

    def set(
        self,
        key: PropertyKey,
        value: Any,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
        strict: bool = False,
    ) -> bool:
        if receiver is None:
            receiver = self
        # Check prototype chain for accessor or non-writable data property
        cur: Optional[JSObject] = self
        while cur is not None:
            desc = cur.properties.get(key)
            if desc is not None:
                if desc.is_accessor:
                    if desc.setter is None or is_undefined(desc.setter):
                        if strict:
                            raise make_js_error("TypeError", f"Cannot set property {key!r} which has only a getter", interpreter)
                        return False
                    desc.setter.call(receiver, [value], interpreter)
                    return True
                if not desc.writable:
                    if strict:
                        raise make_js_error("TypeError", f"Cannot assign to read only property {key!r}", interpreter)
                    return False
                break
            cur = cur.prototype

        # Own property update or creation on receiver
        own = receiver.properties.get(key)
        if own is not None:
            if own.is_accessor:
                if own.setter is None or is_undefined(own.setter):
                    return False
                own.setter.call(receiver, [value], interpreter)
                return True
            if not own.writable:
                return False
            own.value = value
            return True
        if not receiver.extensible:
            if strict:
                raise make_js_error("TypeError", f"Cannot add property {key!r}, object is not extensible", interpreter)
            return False
        return receiver.define_own_property(key, PropertyDescriptor(value=value, writable=True, enumerable=True, configurable=True), interpreter)

    def delete_property(self, key: PropertyKey) -> bool:
        desc = self.properties.get(key)
        if desc is None:
            return True
        if not desc.configurable:
            return False
        del self.properties[key]
        return True

    def own_keys(self, include_symbols: bool = True, enumerable_only: bool = False) -> List[PropertyKey]:
        str_keys: List[PropertyKey] = []
        sym_keys: List[PropertyKey] = []
        int_keys: List[Tuple[int, str]] = []
        for k, desc in self.properties.items():
            if enumerable_only and not desc.enumerable:
                continue
            if isinstance(k, JSSymbol):
                if include_symbols:
                    sym_keys.append(k)
            elif isinstance(k, str):
                if k.isdigit() and str(int(k)) == k and int(k) < 2**32 - 1:
                    int_keys.append((int(k), k))
                else:
                    str_keys.append(k)
        int_keys.sort(key=lambda x: x[0])
        return [k for _, k in int_keys] + str_keys + sym_keys


class JSArray(JSObject):
    """JavaScript Array with `length` invariant and fast indexed storage."""

    def __init__(self, elements: Optional[List[Any]] = None, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self._elements: List[Any] = list(elements or [])
        self.define_own_property_value(
            "length", float(len(self._elements)), writable=True, enumerable=False, configurable=False
        )

    @property
    def length(self) -> int:
        return len(self._elements)

    def _sync_length(self) -> None:
        self.properties["length"].value = float(len(self._elements))

    def _parse_index(self, key: PropertyKey) -> Optional[int]:
        if isinstance(key, str) and key.isdigit():
            idx = int(key)
            if str(idx) == key and 0 <= idx < 2**32 - 1:
                return idx
        return None

    def has_own_property(self, key: PropertyKey) -> bool:
        idx = self._parse_index(key)
        if idx is not None:
            return idx < len(self._elements)
        return super().has_own_property(key)

    def get(
        self,
        key: PropertyKey,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
    ) -> Any:
        idx = self._parse_index(key)
        if idx is not None:
            if idx < len(self._elements):
                return self._elements[idx]
            return super().get(key, interpreter, receiver)
        if key == "length":
            return float(len(self._elements))
        return super().get(key, interpreter, receiver)

    def set(
        self,
        key: PropertyKey,
        value: Any,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
        strict: bool = False,
    ) -> bool:
        if key == "length":
            new_len_f = to_number(value, interpreter)
            if new_len_f != new_len_f or new_len_f < 0 or new_len_f % 1 != 0:
                raise make_js_error("RangeError", "Invalid array length", interpreter)
            new_len = int(new_len_f)
            if new_len < len(self._elements):
                del self._elements[new_len:]
            elif new_len > len(self._elements):
                self._elements.extend([UNDEFINED] * (new_len - len(self._elements)))
            self._sync_length()
            return True
        idx = self._parse_index(key)
        if idx is not None:
            if idx >= len(self._elements):
                self._elements.extend([UNDEFINED] * (idx - len(self._elements) + 1))
            self._elements[idx] = value
            self._sync_length()
            return True
        return super().set(key, value, interpreter, receiver, strict)

    def delete_property(self, key: PropertyKey) -> bool:
        idx = self._parse_index(key)
        if idx is not None:
            if idx < len(self._elements):
                self._elements[idx] = UNDEFINED
            return True
        return super().delete_property(key)

    def own_keys(self, include_symbols: bool = True, enumerable_only: bool = False) -> List[PropertyKey]:
        keys: List[PropertyKey] = [str(i) for i in range(len(self._elements))]
        for k in super().own_keys(include_symbols=include_symbols, enumerable_only=enumerable_only):
            if k != "length" and self._parse_index(k) is None:
                keys.append(k)
            elif k == "length" and not enumerable_only:
                keys.append("length")
        return keys

    def to_list(self) -> List[Any]:
        return list(self._elements)


class JSProxy(JSObject):
    """ECMAScript Proxy object delegating internal operations to handler traps."""

    def __init__(self, target: JSObject, handler: JSObject, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=target.prototype if prototype is None else prototype)
        self.target = target
        self.handler = handler
        self.is_callable = is_callable(target)

    def _trap(self, name: str, interpreter: Optional[Any]) -> Any:
        fn = self.handler.get(name, interpreter)
        if is_undefined(fn) or is_null(fn):
            return None
        if not is_callable(fn):
            raise make_js_error("TypeError", f"Proxy handler.{name} is not a function", interpreter)
        return fn

    def get(
        self,
        key: PropertyKey,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
    ) -> Any:
        trap = self._trap("get", interpreter)
        if trap is not None:
            return trap.call(self.handler, [self.target, key, receiver or self], interpreter)
        return self.target.get(key, interpreter, receiver or self)

    def set(
        self,
        key: PropertyKey,
        value: Any,
        interpreter: Optional[Any] = None,
        receiver: Optional[JSObject] = None,
        strict: bool = False,
    ) -> bool:
        trap = self._trap("set", interpreter)
        if trap is not None:
            from .conversions import to_boolean

            res = trap.call(self.handler, [self.target, key, value, receiver or self], interpreter)
            return to_boolean(res)
        return self.target.set(key, value, interpreter, receiver or self, strict)

    def has_property(self, key: PropertyKey) -> bool:
        trap = self._trap("has", None)
        if trap is not None:
            from .conversions import to_boolean

            return to_boolean(trap.call(self.handler, [self.target, key], None))
        return self.target.has_property(key)

    def delete_property(self, key: PropertyKey) -> bool:
        trap = self._trap("deleteProperty", None)
        if trap is not None:
            from .conversions import to_boolean

            return to_boolean(trap.call(self.handler, [self.target, key], None))
        return self.target.delete_property(key)

    def define_own_property(
        self,
        key: PropertyKey,
        desc: PropertyDescriptor,
        interpreter: Optional[Any] = None,
    ) -> bool:
        trap = self._trap("defineProperty", interpreter)
        if trap is not None:
            from .conversions import to_boolean
            desc_obj = JSObject(prototype=interpreter.object_prototype if interpreter else None)
            desc_obj.define_own_property_value("value", desc.value)
            desc_obj.define_own_property_value("writable", desc.writable)
            desc_obj.define_own_property_value("enumerable", desc.enumerable)
            desc_obj.define_own_property_value("configurable", desc.configurable)
            return to_boolean(trap.call(self.handler, [self.target, key, desc_obj], interpreter))
        return self.target.define_own_property(key, desc, interpreter)

    def own_keys(self, include_symbols: bool = True, enumerable_only: bool = False) -> List[PropertyKey]:
        trap = self._trap("ownKeys", None)
        if trap is not None:
            res = trap.call(self.handler, [self.target], None)
            if isinstance(res, JSArray):
                return [to_property_key(k) for k in res.to_list()]
        return self.target.own_keys(include_symbols=include_symbols, enumerable_only=enumerable_only)

    def call(self, this_arg: Any, args: List[Any], interpreter: Optional[Any] = None) -> Any:
        trap = self._trap("apply", interpreter)
        if trap is not None:
            arg_arr = JSArray(args, prototype=interpreter.array_prototype if interpreter else None)
            return trap.call(self.handler, [self.target, this_arg, arg_arr], interpreter)
        return self.target.call(this_arg, args, interpreter)  # type: ignore[attr-defined]

    def construct(self, args: List[Any], interpreter: Optional[Any] = None, new_target: Optional[Any] = None) -> Any:
        trap = self._trap("construct", interpreter)
        if trap is not None:
            arg_arr = JSArray(args, prototype=interpreter.array_prototype if interpreter else None)
            return trap.call(self.handler, [self.target, arg_arr, new_target or self], interpreter)
        return self.target.construct(args, interpreter, new_target)  # type: ignore[attr-defined]
