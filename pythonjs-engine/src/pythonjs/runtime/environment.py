"""Lexical environments, variable hoisting, TDZ, and `this`/`super` bindings."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Set

from .errors import make_js_error
from .values import SYM_UNSCOPABLES, UNDEFINED, UNSET


class LexicalEnvironment:
    """ECMAScript LexicalEnvironment / EnvironmentRecord."""

    def __init__(
        self,
        parent: Optional[LexicalEnvironment] = None,
        is_var_scope: bool = False,
        this_binding: Any = UNSET,
        home_object: Optional[Any] = None,
        super_class: Optional[Any] = None,
        global_object: Optional[Any] = None,
        active_constructor: Optional[Any] = None,
        private_brand: Optional[Any] = None,
        with_object: Optional[Any] = None,
        is_async_gen: bool = False,
    ) -> None:
        self.parent = parent
        self.is_var_scope = is_var_scope
        self.bindings: Dict[str, Any] = {}
        self.live_bindings: Dict[str, Callable[[], Any]] = {}
        self.tdz: Set[str] = set()
        self.consts: Set[str] = set()
        self.this_binding = this_binding
        self.home_object = home_object
        self.super_class = super_class
        self.global_object = global_object
        self.active_constructor = active_constructor
        self.private_brand = private_brand
        self.with_object = with_object
        self.is_async_gen = is_async_gen

    def nearest_var_env(self) -> LexicalEnvironment:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if cur.is_var_scope or cur.parent is None:
                return cur
            cur = cur.parent
        return self

    def declare_var(self, name: str, value: Any = UNDEFINED) -> None:
        target = self.nearest_var_env()
        if name not in target.bindings:
            target.bindings[name] = value
            if target.global_object is not None:
                target.global_object.set(name, value)
        elif value is not UNDEFINED:
            target.bindings[name] = value
            if target.global_object is not None:
                target.global_object.set(name, value)

    def declare_lexical_uninitialized(self, name: str, is_const: bool = False) -> None:
        self.bindings[name] = UNSET
        self.tdz.add(name)
        if is_const:
            self.consts.add(name)

    def initialize_lexical(self, name: str, value: Any) -> None:
        self.bindings[name] = value
        self.tdz.discard(name)

    def declare_lexical(self, name: str, value: Any, is_const: bool = False) -> None:
        self.bindings[name] = value
        self.tdz.discard(name)
        if is_const:
            self.consts.add(name)

    def declare_live_import(self, name: str, getter: Callable[[], Any]) -> None:
        self.live_bindings[name] = getter
        self.consts.add(name)
        self.tdz.discard(name)

    def has_binding(self, name: str) -> bool:
        return name in self.bindings or name in self.live_bindings

    def _with_has(self, with_obj: Any, name: str, interpreter: Optional[Any]) -> bool:
        if not with_obj.has_property(name):
            return False
        unscopables = with_obj.get(SYM_UNSCOPABLES, interpreter) if hasattr(with_obj, "get") else UNDEFINED
        if hasattr(unscopables, "get") and unscopables.has_property(name):
            from .conversions import to_boolean
            if to_boolean(unscopables.get(name, interpreter)):
                return False
        return True

    def _find_env(self, name: str, interpreter: Optional[Any] = None) -> Optional[LexicalEnvironment]:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if name in cur.bindings or name in cur.live_bindings:
                return cur
            if cur.with_object is not None and self._with_has(cur.with_object, name, interpreter):
                return cur
            if cur.global_object is not None and cur.global_object.has_property(name):
                return cur
            cur = cur.parent
        return None

    def get(self, name: str, interpreter: Optional[Any] = None) -> Any:
        env = self._find_env(name, interpreter)
        if env is None:
            raise make_js_error("ReferenceError", f"{name} is not defined", interpreter)
        if name in env.tdz:
            raise make_js_error("ReferenceError", f"Cannot access '{name}' before initialization", interpreter)
        if name in env.live_bindings:
            return env.live_bindings[name]()
        if name in env.bindings:
            return env.bindings[name]
        if env.with_object is not None:
            return env.with_object.get(name, interpreter)
        if env.global_object is not None:
            return env.global_object.get(name, interpreter)
        raise make_js_error("ReferenceError", f"{name} is not defined", interpreter)

    def set(self, name: str, value: Any, interpreter: Optional[Any] = None, strict: bool = False) -> None:
        env = self._find_env(name, interpreter)
        if env is None:
            if strict:
                raise make_js_error("ReferenceError", f"{name} is not defined", interpreter)
            # Sloppy mode assigns to global object
            root = self
            while root.parent is not None:
                root = root.parent
            root.bindings[name] = value
            if root.global_object is not None:
                root.global_object.set(name, value, interpreter)
            return
        if name in env.tdz:
            raise make_js_error("ReferenceError", f"Cannot access '{name}' before initialization", interpreter)
        if name in env.consts:
            raise make_js_error("TypeError", f"Assignment to constant variable '{name}'", interpreter)
        if name in env.bindings:
            env.bindings[name] = value
            if env.global_object is not None and env.global_object.has_own_property(name):
                env.global_object.set(name, value, interpreter)
        elif env.with_object is not None:
            env.with_object.set(name, value, interpreter)
        elif env.global_object is not None:
            env.global_object.set(name, value, interpreter)

    def get_this(self, interpreter: Optional[Any] = None) -> Any:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if cur.this_binding is not UNSET:
                return cur.this_binding
            cur = cur.parent
        return UNDEFINED

    def get_super_info(self) -> tuple[Optional[Any], Optional[Any]]:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if cur.home_object is not None or cur.super_class is not None:
                return cur.home_object, cur.super_class
            cur = cur.parent
        return None, None

    def get_private_brand(self) -> Optional[Any]:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if cur.private_brand is not None:
                return cur.private_brand
            cur = cur.parent
        return None

    def in_async_generator(self) -> bool:
        cur: Optional[LexicalEnvironment] = self
        while cur is not None:
            if cur.is_async_gen:
                return True
            if cur.is_var_scope:
                return False
            cur = cur.parent
        return False
