"""Function execution objects, closures, `bind`, classes, and Generators."""

from __future__ import annotations

from typing import Any, Callable, Dict, Generator, List, Optional

from ..parser import ast_nodes as ast
from .conversions import is_callable, to_string
from .environment import LexicalEnvironment
from .errors import JSErrorException, make_js_error
from .objects import JSArray, JSObject
from .values import NULL, SYM_ASYNC_ITERATOR, SYM_ITERATOR, UNDEFINED, is_null, is_undefined


class JSCallable(JSObject):
    """Base class for all callable JavaScript objects."""

    def __init__(self, prototype: Optional[JSObject] = None, name: str = "") -> None:
        super().__init__(prototype=prototype)
        self.is_callable = True
        self.name = name

    def call(self, this_arg: Any, args: List[Any], interpreter: Optional[Any] = None) -> Any:
        raise NotImplementedError

    def construct(self, args: List[Any], interpreter: Optional[Any] = None, new_target: Optional[Any] = None) -> Any:
        raise make_js_error("TypeError", f"{self.name or 'Function'} is not a constructor", interpreter)


class JSNativeFunction(JSCallable):
    """Wraps a Python callable as a JavaScript built-in function or constructor."""

    def __init__(
        self,
        name: str,
        fn: Callable[..., Any],
        length: int = 0,
        prototype: Optional[JSObject] = None,
        is_constructor: bool = False,
        construct_fn: Optional[Callable[..., Any]] = None,
    ) -> None:
        super().__init__(prototype=prototype, name=name)
        self.fn = fn
        self.is_constructor = is_constructor
        self.construct_fn = construct_fn
        self.define_own_property_value("name", name, writable=False, enumerable=False, configurable=True)
        self.define_own_property_value("length", float(length), writable=False, enumerable=False, configurable=True)

    def call(self, this_arg: Any, args: List[Any], interpreter: Optional[Any] = None) -> Any:
        return self.fn(this_arg, args, interpreter)

    def construct(self, args: List[Any], interpreter: Optional[Any] = None, new_target: Optional[Any] = None) -> Any:
        if not self.is_constructor:
            raise make_js_error("TypeError", f"{self.name} is not a constructor", interpreter)
        if self.construct_fn is not None:
            return self.construct_fn(args, interpreter, new_target or self)
        proto = self.get("prototype", interpreter)
        if not isinstance(proto, JSObject):
            proto = interpreter.object_prototype if interpreter else None
        instance = JSObject(prototype=proto)
        res = self.fn(instance, args, interpreter)
        if isinstance(res, JSObject):
            return res
        return instance


class JSBoundFunction(JSCallable):
    """Function created via `Function.prototype.bind`."""

    def __init__(
        self,
        target: JSCallable,
        bound_this: Any,
        bound_args: List[Any],
        prototype: Optional[JSObject] = None,
    ) -> None:
        super().__init__(prototype=prototype, name=f"bound {target.name}")
        self.target = target
        self.bound_this = bound_this
        self.bound_args = list(bound_args)
        self.define_own_property_value("name", self.name, writable=False, enumerable=False, configurable=True)

    def call(self, this_arg: Any, args: List[Any], interpreter: Optional[Any] = None) -> Any:
        return self.target.call(self.bound_this, self.bound_args + args, interpreter)

    def construct(self, args: List[Any], interpreter: Optional[Any] = None, new_target: Optional[Any] = None) -> Any:
        nt = self.target if (new_target is None or new_target is self) else new_target
        return self.target.construct(self.bound_args + args, interpreter, nt)


class JSFunction(JSCallable):
    """User-defined JavaScript function (declaration, expression, arrow, method, class constructor)."""

    def __init__(
        self,
        name: str,
        params: List[ast.Pattern],
        body: ast.BlockStatement | ast.Expression,
        closure_env: LexicalEnvironment,
        interpreter: Any,
        is_arrow: bool = False,
        is_async: bool = False,
        is_generator: bool = False,
        is_expression_body: bool = False,
        home_object: Optional[JSObject] = None,
        super_class: Optional[Any] = None,
        is_class_constructor: bool = False,
        class_fields: Optional[List[ast.PropertyDefinition]] = None,
    ) -> None:
        super().__init__(prototype=interpreter.function_prototype, name=name)
        self.params = params
        self.body = body
        self.closure_env = closure_env
        self.interpreter = interpreter
        self.is_arrow = is_arrow
        self.is_async = is_async
        self.is_generator = is_generator
        self.is_expression_body = is_expression_body
        self.home_object = home_object
        self.super_class = super_class
        self.is_class_constructor = is_class_constructor
        self.class_fields = class_fields or []
        self.private_brand: Optional[Any] = None
        self.private_fields: List[Any] = []
        self.private_methods: Dict[str, Any] = {}
        self.private_accessors: Dict[str, Any] = {}
        self.static_private_methods: Dict[str, Any] = {}
        self.static_private_accessors: Dict[str, Any] = {}

        self.define_own_property_value("name", name, writable=False, enumerable=False, configurable=True)
        param_len = sum(1 for p in params if not isinstance(p, (ast.RestElement, ast.AssignmentPattern)))
        self.define_own_property_value("length", float(param_len), writable=False, enumerable=False, configurable=True)

        if not is_arrow and not is_async:
            fn_proto = JSObject(prototype=interpreter.object_prototype)
            fn_proto.define_own_property_value("constructor", self, writable=True, enumerable=False, configurable=True)
            self.define_own_property_value("prototype", fn_proto, writable=True, enumerable=False, configurable=False)

    def call(self, this_arg: Any, args: List[Any], interpreter: Optional[Any] = None) -> Any:
        interp = interpreter or self.interpreter
        if self.is_class_constructor:
            raise make_js_error("TypeError", f"Class constructor {self.name or ''} cannot be invoked without 'new'", interp)
        return interp.invoke_js_function(self, this_arg, args)

    def construct(self, args: List[Any], interpreter: Optional[Any] = None, new_target: Optional[Any] = None) -> Any:
        interp = interpreter or self.interpreter
        if self.is_arrow or self.is_async or self.is_generator:
            raise make_js_error("TypeError", f"{self.name or 'Function'} is not a constructor", interp)
        return interp.construct_js_function(self, args, new_target or self)


class JSGenerator(JSObject):
    """JavaScript Generator object implementing the Iterator & Generator protocol."""

    def __init__(self, py_gen: Generator[Any, Any, Any], interpreter: Any) -> None:
        super().__init__(prototype=interpreter.generator_prototype)
        self._py_gen = py_gen
        self._interpreter = interpreter
        self._started = False
        self._closed = False

        # [Symbol.iterator]() returns this
        self.define_own_property_value(
            SYM_ITERATOR,
            JSNativeFunction("[Symbol.iterator]", lambda this_arg, args, interp: this_arg, 0, interpreter.function_prototype),
            writable=True,
            enumerable=False,
            configurable=True,
        )

    def _iter_result(self, value: Any, done: bool) -> JSObject:
        res = JSObject(prototype=self._interpreter.object_prototype)
        res.define_own_property_value("value", value)
        res.define_own_property_value("done", done)
        return res

    def next(self, send_val: Any = UNDEFINED) -> JSObject:
        if self._closed:
            return self._iter_result(UNDEFINED, True)
        try:
            if not self._started:
                self._started = True
                val = next(self._py_gen)
            else:
                val = self._py_gen.send(send_val)
            return self._iter_result(val, False)
        except StopIteration as stop:
            self._closed = True
            return self._iter_result(stop.value if stop.value is not None else UNDEFINED, True)
        except Exception:
            self._closed = True
            raise

    def return_value(self, value: Any = UNDEFINED) -> JSObject:
        self._closed = True
        self._py_gen.close()
        return self._iter_result(value, True)

    def throw_error(self, err_val: Any) -> JSObject:
        if self._closed:
            raise JSErrorException(err_val)
        try:
            if not self._started:
                self._closed = True
                raise JSErrorException(err_val)
            val = self._py_gen.throw(JSErrorException(err_val))
            return self._iter_result(val, False)
        except StopIteration as stop:
            self._closed = True
            return self._iter_result(stop.value if stop.value is not None else UNDEFINED, True)
        except Exception:
            self._closed = True
            raise


class JSAsyncGenerator(JSObject):
    """JavaScript AsyncGenerator object implementing [Symbol.asyncIterator]."""

    def __init__(self, py_gen: Generator[Any, Any, Any], interpreter: Any) -> None:
        super().__init__(prototype=interpreter.object_prototype)
        self._py_gen = py_gen
        self._interpreter = interpreter
        self._started = False
        self._closed = False

        self.define_own_property_value(
            SYM_ASYNC_ITERATOR,
            JSNativeFunction("[Symbol.asyncIterator]", lambda this_arg, args, interp: this_arg, 0, interpreter.function_prototype),
            writable=True,
            enumerable=False,
            configurable=True,
        )
        self.define_own_property_value(
            "next",
            JSNativeFunction("next", lambda this_arg, args, interp: self.next(args[0] if args else UNDEFINED), 1, interpreter.function_prototype),
            writable=True,
            enumerable=False,
            configurable=True,
        )
        self.define_own_property_value(
            "return",
            JSNativeFunction("return", lambda this_arg, args, interp: self.return_value(args[0] if args else UNDEFINED), 1, interpreter.function_prototype),
            writable=True,
            enumerable=False,
            configurable=True,
        )
        self.define_own_property_value(
            "throw",
            JSNativeFunction("throw", lambda this_arg, args, interp: self.throw_error(args[0] if args else UNDEFINED), 1, interpreter.function_prototype),
            writable=True,
            enumerable=False,
            configurable=True,
        )

    def _iter_result(self, value: Any, done: bool) -> JSObject:
        res = JSObject(prototype=self._interpreter.object_prototype)
        res.define_own_property_value("value", value)
        res.define_own_property_value("done", done)
        return res

    def _drive(self, send_val: Any = UNDEFINED, is_throw: bool = False, err_val: Any = UNDEFINED) -> Any:
        from .builtins.promise_builtin import JSPromise
        from .interpreter import _AwaitMarker

        outer = JSPromise(self._interpreter)
        if self._closed:
            outer.resolve(self._iter_result(UNDEFINED, True))
            return outer

        def step(val: Any = UNDEFINED, throw_flag: bool = False, err: Any = UNDEFINED) -> None:
            try:
                if throw_flag:
                    yielded = self._py_gen.throw(JSErrorException(err))
                elif not self._started:
                    self._started = True
                    yielded = next(self._py_gen)
                else:
                    yielded = self._py_gen.send(val)
            except StopIteration as stop:
                self._closed = True
                outer.resolve(self._iter_result(stop.value if stop.value is not None else UNDEFINED, True))
                return
            except JSErrorException as exc:
                self._closed = True
                outer.reject(exc.js_value)
                return
            except Exception as exc:
                self._closed = True
                outer.reject(make_js_error("Error", str(exc), self._interpreter).js_value)
                return

            if isinstance(yielded, _AwaitMarker):
                awaited = yielded.value
                p = awaited if isinstance(awaited, JSPromise) else self._interpreter._resolved_promise(awaited)
                p.then(
                    JSNativeFunction("ok", lambda t, a, i: step(a[0] if a else UNDEFINED) or UNDEFINED, 1),
                    JSNativeFunction("err", lambda t, a, i: step(throw_flag=True, err=a[0] if a else UNDEFINED) or UNDEFINED, 1),
                )
            else:
                outer.resolve(self._iter_result(yielded, False))

        step(send_val, is_throw, err_val)
        return outer

    def next(self, send_val: Any = UNDEFINED) -> Any:
        return self._drive(send_val=send_val)

    def return_value(self, value: Any = UNDEFINED) -> Any:
        from .builtins.promise_builtin import JSPromise
        self._closed = True
        self._py_gen.close()
        p = JSPromise(self._interpreter)
        p.resolve(self._iter_result(value, True))
        return p

    def throw_error(self, err_val: Any = UNDEFINED) -> Any:
        if not self._started:
            from .builtins.promise_builtin import JSPromise
            self._closed = True
            p = JSPromise(self._interpreter)
            p.reject(err_val)
            return p
        return self._drive(is_throw=True, err_val=err_val)
