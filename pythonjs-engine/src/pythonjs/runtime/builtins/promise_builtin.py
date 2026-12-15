"""Built-in Promise implementation with microtask scheduling."""

from __future__ import annotations

from typing import Any, Callable, List, Optional, Tuple

from ..conversions import is_callable
from ..errors import JSErrorException, make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import SYM_TO_STRING_TAG, UNDEFINED, is_undefined


class JSPromise(JSObject):
    """ECMAScript Promise with pending/fulfilled/rejected states and microtask reaction queue."""

    def __init__(self, interpreter: Any, prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype or interpreter.promise_prototype)
        self.interpreter = interpreter
        self.state = "pending"  # "pending" | "fulfilled" | "rejected"
        self.result: Any = UNDEFINED
        self._reactions: List[Tuple[Optional[Any], Optional[Any], JSPromise]] = []

    def resolve(self, value: Any) -> None:
        if self.state != "pending":
            return
        if value is self:
            self.reject(make_js_error("TypeError", "Chaining cycle detected for promise", self.interpreter).js_value)
            return
        # Handle thenable / JSPromise unwrapping
        if isinstance(value, JSPromise):
            value.then(
                JSNativeFunction("res", lambda t, a, i: self.resolve(a[0] if a else UNDEFINED) or UNDEFINED, 1),
                JSNativeFunction("rej", lambda t, a, i: self.reject(a[0] if a else UNDEFINED) or UNDEFINED, 1),
            )
            return
        if isinstance(value, JSObject):
            then_fn = value.get("then", self.interpreter)
            if is_callable(then_fn):
                def run_then() -> None:
                    called = False
                    def res_cb(t: Any, a: List[Any], i: Any) -> Any:
                        nonlocal called
                        if not called:
                            called = True
                            self.resolve(a[0] if a else UNDEFINED)
                        return UNDEFINED
                    def rej_cb(t: Any, a: List[Any], i: Any) -> Any:
                        nonlocal called
                        if not called:
                            called = True
                            self.reject(a[0] if a else UNDEFINED)
                        return UNDEFINED
                    try:
                        then_fn.call(value, [JSNativeFunction("resolve", res_cb, 1), JSNativeFunction("reject", rej_cb, 1)], self.interpreter)
                    except JSErrorException as exc:
                        if not called:
                            self.reject(exc.js_value)
                self.interpreter.event_loop.enqueue_microtask(run_then)
                return

        self.state = "fulfilled"
        self.result = value
        self._trigger_reactions()

    def reject(self, reason: Any) -> None:
        if self.state != "pending":
            return
        self.state = "rejected"
        self.result = reason
        self._trigger_reactions()

    def _trigger_reactions(self) -> None:
        reactions = self._reactions
        self._reactions = []
        for on_fulfilled, on_rejected, child in reactions:
            self._schedule_reaction(on_fulfilled, on_rejected, child)

    def _schedule_reaction(self, on_fulfilled: Optional[Any], on_rejected: Optional[Any], child: JSPromise) -> None:
        def job() -> None:
            handler = on_fulfilled if self.state == "fulfilled" else on_rejected
            if handler is None or not is_callable(handler):
                if self.state == "fulfilled":
                    child.resolve(self.result)
                else:
                    child.reject(self.result)
                return
            try:
                res = handler.call(UNDEFINED, [self.result], self.interpreter)
                child.resolve(res)
            except JSErrorException as exc:
                child.reject(exc.js_value)

        self.interpreter.event_loop.enqueue_microtask(job)

    def then(self, on_fulfilled: Optional[Any] = None, on_rejected: Optional[Any] = None) -> JSPromise:
        child = JSPromise(self.interpreter)
        f_cb = on_fulfilled if is_callable(on_fulfilled) else None
        r_cb = on_rejected if is_callable(on_rejected) else None
        if self.state == "pending":
            self._reactions.append((f_cb, r_cb, child))
        else:
            self._schedule_reaction(f_cb, r_cb, child)
        return child


def install_promise_builtins(interp: Any) -> None:
    fn_proto = interp.function_prototype
    p_proto = interp.promise_prototype
    p_proto.define_own_property_value(SYM_TO_STRING_TAG, "Promise", writable=False, enumerable=False, configurable=True)

    def _req_promise(t: Any, i: Any) -> JSPromise:
        if isinstance(t, JSPromise):
            return t
        raise make_js_error("TypeError", "Method Promise.prototype called on incompatible receiver", i)

    p_proto.define_own_property_value(
        "then",
        JSNativeFunction("then", lambda t, a, i: _req_promise(t, i).then(a[0] if a else None, a[1] if len(a) > 1 else None), 2, fn_proto),
        enumerable=False,
    )
    p_proto.define_own_property_value(
        "catch",
        JSNativeFunction("catch", lambda t, a, i: _req_promise(t, i).then(None, a[0] if a else None), 1, fn_proto),
        enumerable=False,
    )

    def finally_fn(t: Any, a: List[Any], i: Any) -> JSPromise:
        p = _req_promise(t, i)
        cb = a[0] if a else UNDEFINED
        if not is_callable(cb):
            return p.then(cb, cb)
        def on_f(t2: Any, a2: List[Any], i2: Any) -> Any:
            val = a2[0] if a2 else UNDEFINED
            res = cb.call(UNDEFINED, [], i2)
            return JSPromise.resolve_static(i2, res).then(JSNativeFunction("val", lambda t3, a3, i3: val, 0))
        def on_r(t2: Any, a2: List[Any], i2: Any) -> Any:
            err = a2[0] if a2 else UNDEFINED
            res = cb.call(UNDEFINED, [], i2)
            def rethrow(t3: Any, a3: List[Any], i3: Any) -> Any:
                raise JSErrorException(err)
            return JSPromise.resolve_static(i2, res).then(JSNativeFunction("rethrow", rethrow, 0))
        return p.then(JSNativeFunction("f", on_f, 1), JSNativeFunction("r", on_r, 1))

    JSPromise.resolve_static = staticmethod(lambda i, v: v if isinstance(v, JSPromise) else _resolved(i, v))  # type: ignore[attr-defined]
    p_proto.define_own_property_value("finally", JSNativeFunction("finally", finally_fn, 1, fn_proto), enumerable=False)

    def _resolved(i: Any, v: Any) -> JSPromise:
        p = JSPromise(i)
        p.resolve(v)
        return p

    def _rejected(i: Any, r: Any) -> JSPromise:
        p = JSPromise(i)
        p.reject(r)
        return p

    def promise_construct(a: List[Any], i: Any, nt: Any) -> JSPromise:
        executor = a[0] if a else UNDEFINED
        if not is_callable(executor):
            raise make_js_error("TypeError", "Promise resolver is not a function", i)
        p = JSPromise(i)
        res_fn = JSNativeFunction("resolve", lambda t, args, i2: p.resolve(args[0] if args else UNDEFINED) or UNDEFINED, 1, fn_proto)
        rej_fn = JSNativeFunction("reject", lambda t, args, i2: p.reject(args[0] if args else UNDEFINED) or UNDEFINED, 1, fn_proto)
        try:
            executor.call(UNDEFINED, [res_fn, rej_fn], i)
        except JSErrorException as exc:
            p.reject(exc.js_value)
        return p

    def promise_all(t: Any, a: List[Any], i: Any) -> JSPromise:
        items = i.iterate(a[0] if a else UNDEFINED)
        out = JSPromise(i)
        if not items:
            out.resolve(JSArray([], prototype=i.array_prototype))
            return out
        results = [UNDEFINED] * len(items)
        remaining = len(items)
        for idx, item in enumerate(items):
            p = item if isinstance(item, JSPromise) else _resolved(i, item)
            def make_ok(index: int) -> JSNativeFunction:
                def ok(t2: Any, a2: List[Any], i2: Any) -> Any:
                    nonlocal remaining
                    results[index] = a2[0] if a2 else UNDEFINED
                    remaining -= 1
                    if remaining == 0:
                        out.resolve(JSArray(results, prototype=i.array_prototype))
                    return UNDEFINED
                return JSNativeFunction("ok", ok, 1)
            p.then(make_ok(idx), JSNativeFunction("err", lambda t2, a2, i2: out.reject(a2[0] if a2 else UNDEFINED) or UNDEFINED, 1))
        return out

    def promise_race(t: Any, a: List[Any], i: Any) -> JSPromise:
        items = i.iterate(a[0] if a else UNDEFINED)
        out = JSPromise(i)
        for item in items:
            p = item if isinstance(item, JSPromise) else _resolved(i, item)
            p.then(
                JSNativeFunction("ok", lambda t2, a2, i2: out.resolve(a2[0] if a2 else UNDEFINED) or UNDEFINED, 1),
                JSNativeFunction("err", lambda t2, a2, i2: out.reject(a2[0] if a2 else UNDEFINED) or UNDEFINED, 1),
            )
        return out

    def promise_all_settled(t: Any, a: List[Any], i: Any) -> JSPromise:
        items = i.iterate(a[0] if a else UNDEFINED)
        out = JSPromise(i)
        if not items:
            out.resolve(JSArray([], prototype=i.array_prototype))
            return out
        results = [UNDEFINED] * len(items)
        remaining = len(items)
        for idx, item in enumerate(items):
            p = item if isinstance(item, JSPromise) else _resolved(i, item)
            def make_cb(index: int, status: str) -> JSNativeFunction:
                def cb(t2: Any, a2: List[Any], i2: Any) -> Any:
                    nonlocal remaining
                    obj = JSObject(prototype=i.object_prototype)
                    obj.define_own_property_value("status", status)
                    obj.define_own_property_value("value" if status == "fulfilled" else "reason", a2[0] if a2 else UNDEFINED)
                    results[index] = obj
                    remaining -= 1
                    if remaining == 0:
                        out.resolve(JSArray(results, prototype=i.array_prototype))
                    return UNDEFINED
                return JSNativeFunction(status, cb, 1)
            p.then(make_cb(idx, "fulfilled"), make_cb(idx, "rejected"))
        return out

    def promise_any(t: Any, a: List[Any], i: Any) -> JSPromise:
        items = i.iterate(a[0] if a else UNDEFINED)
        out = JSPromise(i)
        if not items:
            out.reject(make_js_error("AggregateError", "All promises were rejected", i).js_value)
            return out
        errors = [UNDEFINED] * len(items)
        remaining = len(items)
        for idx, item in enumerate(items):
            p = item if isinstance(item, JSPromise) else _resolved(i, item)
            def make_rej(index: int) -> JSNativeFunction:
                def rej(t2: Any, a2: List[Any], i2: Any) -> Any:
                    nonlocal remaining
                    errors[index] = a2[0] if a2 else UNDEFINED
                    remaining -= 1
                    if remaining == 0:
                        err = make_js_error("AggregateError", "All promises were rejected", i).js_value
                        err.define_own_property_value("errors", JSArray(errors, prototype=i.array_prototype))
                        out.reject(err)
                    return UNDEFINED
                return JSNativeFunction("rej", rej, 1)
            p.then(
                JSNativeFunction("ok", lambda t2, a2, i2: out.resolve(a2[0] if a2 else UNDEFINED) or UNDEFINED, 1),
                make_rej(idx),
            )
        return out

    p_ctor = JSNativeFunction(
        "Promise",
        lambda t, a, i: (_ for _ in ()).throw(make_js_error("TypeError", "Constructor Promise requires 'new'", i)),
        1,
        fn_proto,
        is_constructor=True,
        construct_fn=promise_construct,
    )
    p_ctor.define_own_property_value("prototype", p_proto, writable=False, enumerable=False, configurable=False)
    p_proto.define_own_property_value("constructor", p_ctor, enumerable=False)
    p_ctor.define_own_property_value("resolve", JSNativeFunction("resolve", lambda t, a, i: a[0] if a and isinstance(a[0], JSPromise) else _resolved(i, a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    p_ctor.define_own_property_value("reject", JSNativeFunction("reject", lambda t, a, i: _rejected(i, a[0] if a else UNDEFINED), 1, fn_proto), enumerable=False)
    p_ctor.define_own_property_value("all", JSNativeFunction("all", promise_all, 1, fn_proto), enumerable=False)
    p_ctor.define_own_property_value("race", JSNativeFunction("race", promise_race, 1, fn_proto), enumerable=False)
    p_ctor.define_own_property_value("allSettled", JSNativeFunction("allSettled", promise_all_settled, 1, fn_proto), enumerable=False)
    p_ctor.define_own_property_value("any", JSNativeFunction("any", promise_any, 1, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("Promise", p_ctor, enumerable=False)
