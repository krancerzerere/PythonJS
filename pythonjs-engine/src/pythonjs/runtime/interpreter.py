"""JavaScript Runtime Execution Engine, Statement Executor, and Expression Evaluator."""

from __future__ import annotations

import math
import sys
import time
from contextlib import contextmanager
from typing import Any, Dict, Generator, Iterator, List, Optional, TextIO, Tuple, Union

from ..analyzer import SemanticAnalyzer, SemanticResult
from ..lexer import Lexer
from ..parser import Parser
from ..parser import ast_nodes as ast
from .builtins import install_all_builtins
from .builtins.promise_builtin import JSPromise
from .builtins.regexp_builtin import JSRegExp
from .conversions import (
    abstract_equals,
    is_callable,
    js_typeof,
    strict_equals,
    to_boolean,
    to_int32,
    to_number,
    to_primitive,
    to_property_key,
    to_string,
    to_uint32,
)
from .environment import LexicalEnvironment
from .errors import (
    BreakSignal,
    ContinueSignal,
    ExecutionLimitExceeded,
    JSErrorException,
    ReturnSignal,
    make_js_error,
)
from .event_loop import EventLoop
from .functions import JSFunction, JSAsyncGenerator, JSGenerator, JSNativeFunction
from .gc import GCManager
from .modules import JSModuleNamespace, ModuleLoader
from .objects import JSArray, JSObject
from .values import (
    NULL,
    SYM_ASYNC_ITERATOR,
    SYM_HAS_INSTANCE,
    SYM_ITERATOR,
    UNDEFINED,
    UNSET,
    JSBigInt,
    JSSymbol,
    PropertyDescriptor,
    is_bigint,
    is_null,
    is_nullish,
    is_number,
    is_string,
    to_utf16_units,
    utf16_len,
    utf16_unit_at,
    is_undefined,
)


class _AwaitMarker:
    """Internal yield marker for `await` inside async functions."""

    def __init__(self, value: Any) -> None:
        self.value = value


class Interpreter:
    """Complete ECMAScript AST interpreter and runtime."""

    def __init__(
        self,
        stdout: Optional[TextIO] = None,
        stderr: Optional[TextIO] = None,
        max_execution_steps: int = 1_000_000,
        max_execution_seconds: float = 5.0,
    ) -> None:
        if max_execution_steps <= 0:
            raise ValueError("max_execution_steps must be positive")
        if not math.isfinite(max_execution_seconds) or max_execution_seconds <= 0:
            raise ValueError("max_execution_seconds must be finite and positive")
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self.max_execution_steps = max_execution_steps
        self.max_execution_seconds = max_execution_seconds
        self._execution_steps = 0
        self._execution_deadline: Optional[float] = None
        self._execution_depth = 0
        self.event_loop = EventLoop(execution_scope=self._execution_budget_scope)
        self.gc = GCManager()
        self.module_loader = ModuleLoader(self)
        self.call_stack: List[str] = []
        self.current_file: str = "<input>"
        self._strict_mode: bool = False

        # Core prototypes
        self.object_prototype = JSObject(prototype=None)
        self.function_prototype = JSObject(prototype=self.object_prototype)
        self.array_prototype = JSObject(prototype=self.object_prototype)
        self.string_prototype = JSObject(prototype=self.object_prototype)
        self.number_prototype = JSObject(prototype=self.object_prototype)
        self.boolean_prototype = JSObject(prototype=self.object_prototype)
        self.bigint_prototype = JSObject(prototype=self.object_prototype)
        self.regexp_prototype = JSObject(prototype=self.object_prototype)
        self.promise_prototype = JSObject(prototype=self.object_prototype)
        self.generator_prototype = JSObject(prototype=self.object_prototype)
        self.error_prototypes: Dict[str, JSObject] = {}

        self.global_object = JSObject(prototype=self.object_prototype)
        self.global_env = LexicalEnvironment(
            parent=None,
            is_var_scope=True,
            this_binding=self.global_object,
            global_object=self.global_object,
        )

        install_all_builtins(self)
        self._install_generator_prototype()

    def _install_generator_prototype(self) -> None:
        fn_proto = self.function_prototype
        self.generator_prototype.define_own_property_value(
            "next",
            JSNativeFunction("next", lambda t, a, i: t.next(a[0] if a else UNDEFINED), 1, fn_proto),
            enumerable=False,
        )
        self.generator_prototype.define_own_property_value(
            "return",
            JSNativeFunction("return", lambda t, a, i: t.return_value(a[0] if a else UNDEFINED), 1, fn_proto),
            enumerable=False,
        )
        self.generator_prototype.define_own_property_value(
            "throw",
            JSNativeFunction("throw", lambda t, a, i: t.throw_error(a[0] if a else UNDEFINED), 1, fn_proto),
            enumerable=False,
        )

    def box_primitive(self, val: Any) -> JSObject:
        if isinstance(val, bool):
            obj = JSObject(prototype=self.boolean_prototype)
            obj._primitive_value = val  # type: ignore[attr-defined]
            return obj
        if is_number(val):
            obj = JSObject(prototype=self.number_prototype)
            obj._primitive_value = float(val)  # type: ignore[attr-defined]
            return obj
        if is_string(val):
            units = to_utf16_units(val)
            obj = JSObject(prototype=self.string_prototype)
            obj._primitive_value = val  # type: ignore[attr-defined]
            obj.define_own_property_value("length", float(len(units)), writable=False, enumerable=False, configurable=False)
            for idx, ch in enumerate(units):
                obj.define_own_property_value(str(idx), ch, writable=False, enumerable=True, configurable=False)
            return obj
        if isinstance(val, JSSymbol):
            obj = JSObject(prototype=self.object_prototype)
            obj._primitive_value = val  # type: ignore[attr-defined]
            return obj
        if isinstance(val, JSBigInt):
            obj = JSObject(prototype=self.bigint_prototype)
            obj._primitive_value = val  # type: ignore[attr-defined]
            return obj
        return JSObject(prototype=self.object_prototype)

    # --- Public Pipeline ---

    @contextmanager
    def _execution_budget_scope(self) -> Iterator[None]:
        outermost_execution = self._execution_depth == 0
        if outermost_execution:
            self._execution_steps = 0
            self._execution_deadline = time.monotonic() + self.max_execution_seconds
        self._execution_depth += 1
        try:
            yield
        finally:
            self._execution_depth -= 1
            if outermost_execution:
                self._execution_deadline = None
                self._execution_steps = 0

    def _tick_execution_budget(self) -> None:
        if self._execution_deadline is None:
            return
        self._execution_steps += 1
        if self._execution_steps > self.max_execution_steps:
            raise ExecutionLimitExceeded("JavaScript execution exceeded its step limit")
        if self._execution_steps == 1 or self._execution_steps % 64 == 0:
            if time.monotonic() >= self._execution_deadline:
                raise ExecutionLimitExceeded("JavaScript execution exceeded its time limit")

    def check(self, source: str, filename: str = "<input>", source_type: str = "module") -> SemanticResult:
        """Lex, parse, and statically analyze JavaScript source without executing."""
        tokens = Lexer(source, filename=filename).tokenize()
        program = Parser(tokens, source_type=source_type).parse()
        return SemanticAnalyzer().analyze(program)

    def eval_script(self, code: str, env: LexicalEnvironment, strict_caller: bool = False) -> Any:
        from ..lexer import LexerError
        from ..parser import ParseError
        from ..analyzer import SemanticError
        try:
            tokens = Lexer(code, "<eval>").tokenize()
            program = Parser(tokens, source_type="script").parse()
            SemanticAnalyzer().analyze(program)
        except (LexerError, ParseError, SemanticError) as exc:
            raise make_js_error("SyntaxError", str(exc), self)

        is_strict = strict_caller or (
            bool(program.body)
            and isinstance(program.body[0], ast.ExpressionStatement)
            and isinstance(program.body[0].expression, ast.Literal)
            and program.body[0].expression.value == "use strict"
        )
        target_env = LexicalEnvironment(parent=env, is_var_scope=True) if is_strict else env
        prev_strict = self._strict_mode
        self._strict_mode = is_strict
        try:
            self._hoist_declarations(program.body, target_env)
            last_val = UNDEFINED
            for stmt in program.body:
                last_val = self._exec_stmt(stmt, target_env)
            return last_val
        finally:
            self._strict_mode = prev_strict

    def execute(
        self,
        source: str,
        filename: str = "<input>",
        source_type: str = "module",
        drain_event_loop: bool = True,
        env: Optional[LexicalEnvironment] = None,
    ) -> Any:
        """Run the complete execution pipeline on JavaScript source."""
        prev_file = self.current_file
        self.current_file = filename
        try:
            with self._execution_budget_scope():
                sem = self.check(source, filename=filename, source_type=source_type)
                target_env = env or self.global_env
                exports: Dict[str, Any] = {}
                mod_rec = None
                if source_type == "module" and filename not in ("<input>", "<repl>"):
                    from pathlib import Path
                    from .modules import ModuleRecord
                    resolved = str(Path(filename).resolve())
                    mod_rec = ModuleRecord(path=resolved, env=target_env)
                    exports = mod_rec.exports_cache
                    self.module_loader.cache[resolved] = mod_rec
                result = self.execute_module_program(sem.program, target_env, exports, module_path=filename, module_record=mod_rec, strict=(source_type == 'module'))
                if mod_rec is not None:
                    mod_rec.evaluated = True
                if drain_event_loop:
                    self.event_loop.run_until_empty(max_wait_s=self.max_execution_seconds)
                return result
        finally:
            self.current_file = prev_file

    def _prelink_module_exports(
        self,
        stmts: List[ast.Statement],
        env: LexicalEnvironment,
        exports: Dict[str, Any],
        getters: Dict[str, Any],
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ExportNamedDeclaration):
                if stmt.declaration is not None:
                    if isinstance(stmt.declaration, ast.VariableDeclaration):
                        for decl in stmt.declaration.declarations:
                            for name in self._pattern_names(decl.id):
                                getters[name] = (lambda n=name: env.get(n, self))
                    elif isinstance(stmt.declaration, (ast.FunctionDeclaration, ast.ClassDeclaration)) and stmt.declaration.id:
                        name = stmt.declaration.id.name
                        getters[name] = (lambda n=name: env.get(n, self))
                elif stmt.source is None:
                    for spec in stmt.specifiers:
                        local_name = spec.local.name
                        getters[spec.exported.name] = (lambda n=local_name: env.get(n, self))
            elif isinstance(stmt, ast.ExportDefaultDeclaration):
                decl = stmt.declaration
                if isinstance(decl, ast.FunctionDeclaration):
                    fn = self._create_function(decl, env)
                    if decl.id is not None:
                        env.declare_var(decl.id.name, fn)
                    exports["default"] = fn
                    getters["default"] = (lambda: exports["default"])
                else:
                    getters["default"] = (lambda: exports["default"] if "default" in exports else (_ for _ in ()).throw(make_js_error("ReferenceError", "Cannot access 'default' before initialization", self)))

    def _has_top_level_await(self, node: Any) -> bool:
        if isinstance(node, ast.AwaitExpression):
            return True
        if isinstance(node, ast.ForOfStatement) and node.is_await:
            return True
        if isinstance(node, (ast.FunctionDeclaration, ast.FunctionExpression, ast.ArrowFunctionExpression, ast.ClassDeclaration, ast.ClassExpression)):
            return False
        if hasattr(node, "__dataclass_fields__"):
            for fname in node.__dataclass_fields__:
                val = getattr(node, fname)
                if isinstance(val, list):
                    if any(self._has_top_level_await(x) for x in val):
                        return True
                elif hasattr(val, "__dataclass_fields__"):
                    if self._has_top_level_await(val):
                        return True
        return False

    def execute_module_program(
        self,
        program: ast.Program,
        env: LexicalEnvironment,
        exports: Dict[str, Any],
        module_path: Optional[str] = None,
        module_record: Optional[Any] = None,
        strict: bool = True,
    ) -> Any:
        prev_file = self.current_file
        has_use_strict = bool(program.body) and isinstance(program.body[0], ast.ExpressionStatement) and isinstance(program.body[0].expression, ast.Literal) and program.body[0].expression.value == 'use strict'
        prev_strict = self._strict_mode
        self._strict_mode = strict or has_use_strict
        if module_path:
            self.current_file = module_path
        getters = module_record.getters if module_record is not None else {}
        try:
            self._hoist_declarations(program.body, env)
            self._prelink_module_exports(program.body, env, exports, getters)
            has_tla = any(self._has_top_level_await(s) for s in program.body)
            if not has_tla:
                last_val: Any = UNDEFINED
                for stmt in program.body:
                    if isinstance(stmt, ast.ImportDeclaration):
                        self._exec_import(stmt, env, module_path)
                    elif isinstance(stmt, ast.ExportNamedDeclaration):
                        self._exec_export_named(stmt, env, exports, getters, module_path)
                    elif isinstance(stmt, ast.ExportDefaultDeclaration):
                        self._exec_export_default(stmt, env, exports, getters)
                    elif isinstance(stmt, ast.ExportAllDeclaration):
                        mod_rec = self.module_loader.load_module(stmt.source, module_path)
                        if stmt.exported is not None:
                            ns = JSModuleNamespace(mod_rec.getters)
                            exports[stmt.exported.name] = ns
                            getters[stmt.exported.name] = (lambda val=ns: val)
                        else:
                            for k, g in mod_rec.getters.items():
                                if k != "default":
                                    getters[k] = g
                    else:
                        last_val = self._exec_stmt(stmt, env)
                return last_val

            # Top-level await module evaluation
            outer = JSPromise(self)
            def module_coro() -> Generator[Any, Any, Any]:
                last_v: Any = UNDEFINED
                for stmt in program.body:
                    if isinstance(stmt, ast.ImportDeclaration):
                        self._exec_import(stmt, env, module_path)
                    elif isinstance(stmt, ast.ExportNamedDeclaration):
                        if stmt.declaration is not None:
                            yield from self._exec_stmt_gen(stmt.declaration, env)
                            if isinstance(stmt.declaration, ast.VariableDeclaration):
                                for decl in stmt.declaration.declarations:
                                    for name in self._pattern_names(decl.id):
                                        exports[name] = env.get(name, self)
                                        getters[name] = (lambda n=name: env.get(n, self))
                            elif isinstance(stmt.declaration, (ast.FunctionDeclaration, ast.ClassDeclaration)) and stmt.declaration.id:
                                name = stmt.declaration.id.name
                                exports[name] = env.get(name, self)
                                getters[name] = (lambda n=name: env.get(n, self))
                        else:
                            self._exec_export_named(stmt, env, exports, getters, module_path)
                    elif isinstance(stmt, ast.ExportDefaultDeclaration):
                        decl = stmt.declaration
                        if isinstance(decl, (ast.FunctionDeclaration, ast.ClassDeclaration)):
                            self._exec_export_default(stmt, env, exports, getters)
                        else:
                            exports["default"] = yield from self._eval_expr_gen(decl, env)
                            getters["default"] = (lambda: exports["default"])
                    elif isinstance(stmt, ast.ExportAllDeclaration):
                        mod_rec = self.module_loader.load_module(stmt.source, module_path)
                        if stmt.exported is not None:
                            ns = JSModuleNamespace(mod_rec.getters)
                            exports[stmt.exported.name] = ns
                            getters[stmt.exported.name] = (lambda val=ns: val)
                        else:
                            for k, g in mod_rec.getters.items():
                                if k != "default":
                                    getters[k] = g
                    else:
                        last_v = yield from self._exec_stmt_gen(stmt, env)
                return last_v

            gen = module_coro()
            def step(send_val: Any = None, is_throw: bool = False, err_val: Any = None) -> None:
                try:
                    if is_throw:
                        yielded = gen.throw(JSErrorException(err_val))
                    elif send_val is None:
                        yielded = next(gen)
                    else:
                        yielded = gen.send(send_val)
                except StopIteration as stop:
                    outer.resolve(stop.value if stop.value is not None else UNDEFINED)
                    return
                except JSErrorException as exc:
                    outer.reject(exc.js_value)
                    return
                if isinstance(yielded, _AwaitMarker):
                    awaited = yielded.value
                    p_obj = awaited if isinstance(awaited, JSPromise) else self._resolved_promise(awaited)
                    p_obj.then(
                        JSNativeFunction("ok", lambda t, a, i: step(a[0] if a else UNDEFINED) or UNDEFINED, 1),
                        JSNativeFunction("err", lambda t, a, i: step(is_throw=True, err_val=a[0] if a else UNDEFINED) or UNDEFINED, 1),
                    )
            step()
            self.event_loop.run_until_empty()
            if outer.state == "rejected":
                raise JSErrorException(outer.result)
            return outer.result
        finally:
            self.current_file = prev_file
            self._strict_mode = prev_strict

    def _exec_import(self, stmt: ast.ImportDeclaration, env: LexicalEnvironment, referrer: Optional[str]) -> None:
        mod_rec = self.module_loader.load_module(stmt.source, referrer)
        for spec in stmt.specifiers:
            if isinstance(spec, ast.ImportDefaultSpecifier):
                if "default" not in mod_rec.getters:
                    raise make_js_error("SyntaxError", f"Module '{stmt.source}' does not provide a default export", self, stmt.location)
                env.declare_live_import(spec.local.name, mod_rec.getters["default"])
            elif isinstance(spec, ast.ImportNamespaceSpecifier):
                env.initialize_lexical(spec.local.name, JSModuleNamespace(mod_rec.getters))
            elif isinstance(spec, ast.ImportSpecifier):
                if spec.imported.name not in mod_rec.getters:
                    raise make_js_error("SyntaxError", f"Module '{stmt.source}' does not export '{spec.imported.name}'", self, stmt.location)
                env.declare_live_import(spec.local.name, mod_rec.getters[spec.imported.name])

    def _exec_export_named(
        self,
        stmt: ast.ExportNamedDeclaration,
        env: LexicalEnvironment,
        exports: Dict[str, Any],
        getters: Dict[str, Any],
        referrer: Optional[str],
    ) -> None:
        if stmt.declaration is not None:
            self._exec_stmt(stmt.declaration, env)
            if isinstance(stmt.declaration, ast.VariableDeclaration):
                for decl in stmt.declaration.declarations:
                    for name in self._pattern_names(decl.id):
                        exports[name] = env.get(name, self)
                        getters[name] = (lambda n=name: env.get(n, self))
            elif isinstance(stmt.declaration, (ast.FunctionDeclaration, ast.ClassDeclaration)) and stmt.declaration.id:
                name = stmt.declaration.id.name
                exports[name] = env.get(name, self)
                getters[name] = (lambda n=name: env.get(n, self))
            return
        if stmt.source is not None:
            mod_rec = self.module_loader.load_module(stmt.source, referrer)
            for spec in stmt.specifiers:
                if spec.local.name not in mod_rec.getters:
                    raise make_js_error("SyntaxError", f"Module '{stmt.source}' does not export '{spec.local.name}'", self, stmt.location)
                getters[spec.exported.name] = mod_rec.getters[spec.local.name]
        else:
            for spec in stmt.specifiers:
                local_name = spec.local.name
                getters[spec.exported.name] = (lambda n=local_name: env.get(n, self))

    def _exec_export_default(
        self,
        stmt: ast.ExportDefaultDeclaration,
        env: LexicalEnvironment,
        exports: Dict[str, Any],
        getters: Dict[str, Any],
    ) -> None:
        decl = stmt.declaration
        if isinstance(decl, ast.FunctionDeclaration):
            if "default" not in exports:
                fn = self._create_function(decl, env)
                if decl.id is not None:
                    env.declare_var(decl.id.name, fn)
                exports["default"] = fn
            getters["default"] = (lambda: exports["default"])
        elif isinstance(decl, ast.ClassDeclaration):
            cls = self._create_class(decl.id.name if decl.id else "default", decl.super_class, decl.body, env)
            if decl.id is not None:
                env.initialize_lexical(decl.id.name, cls)
            exports["default"] = cls
            getters["default"] = (lambda: exports["default"])
        else:
            exports["default"] = self._eval_expr(decl, env)
            getters["default"] = (lambda: exports["default"])

    # --- Hoisting & Patterns ---

    def _pattern_names(self, pat: ast.Pattern) -> List[str]:
        if isinstance(pat, ast.Identifier):
            return [pat.name]
        if isinstance(pat, ast.RestElement):
            return self._pattern_names(pat.argument)
        if isinstance(pat, ast.AssignmentPattern):
            return self._pattern_names(pat.left)
        if isinstance(pat, ast.ArrayPattern):
            out: List[str] = []
            for el in pat.elements:
                if el is not None:
                    out.extend(self._pattern_names(el))
            return out
        if isinstance(pat, ast.ObjectPattern):
            out = []
            for prop in pat.properties:
                if isinstance(prop, ast.RestElement):
                    out.extend(self._pattern_names(prop.argument))
                else:
                    out.extend(self._pattern_names(prop.value))
            return out
        return []

    def _hoist_declarations(self, stmts: List[ast.Statement], env: LexicalEnvironment) -> None:
        # First hoist var & function declarations
        for stmt in stmts:
            if isinstance(stmt, ast.FunctionDeclaration) and stmt.id is not None:
                fn = self._create_function(stmt, env)
                env.declare_var(stmt.id.name, fn)
            elif isinstance(stmt, ast.VariableDeclaration) and stmt.kind == "var":
                for decl in stmt.declarations:
                    for name in self._pattern_names(decl.id):
                        env.declare_var(name, UNDEFINED)
            elif isinstance(stmt, ast.ClassDeclaration) and stmt.id is not None:
                env.declare_lexical_uninitialized(stmt.id.name, is_const=False)
            elif isinstance(stmt, ast.VariableDeclaration) and stmt.kind in ("let", "const"):
                for decl in stmt.declarations:
                    for name in self._pattern_names(decl.id):
                        env.declare_lexical_uninitialized(name, is_const=(stmt.kind == "const"))
            elif isinstance(stmt, ast.ImportDeclaration):
                for spec in stmt.specifiers:
                    env.declare_lexical_uninitialized(spec.local.name, is_const=True)
            elif isinstance(stmt, ast.ExportNamedDeclaration) and stmt.declaration is not None:
                self._hoist_declarations([stmt.declaration], env)
            elif isinstance(stmt, ast.BlockStatement):
                self._hoist_var_only(stmt.body, env)
            elif isinstance(stmt, ast.IfStatement):
                self._hoist_var_only([stmt.consequent], env)
                if stmt.alternate is not None:
                    self._hoist_var_only([stmt.alternate], env)
            elif isinstance(stmt, (ast.WhileStatement, ast.DoWhileStatement, ast.WithStatement)):
                self._hoist_var_only([stmt.body], env)
            elif isinstance(stmt, ast.ForStatement):
                if isinstance(stmt.init, ast.VariableDeclaration) and stmt.init.kind == "var":
                    self._hoist_var_only([stmt.init], env)
                self._hoist_var_only([stmt.body], env)

    def _hoist_var_only(self, stmts: List[ast.Statement], env: LexicalEnvironment) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.VariableDeclaration) and stmt.kind == "var":
                for decl in stmt.declarations:
                    for name in self._pattern_names(decl.id):
                        env.declare_var(name, UNDEFINED)
            elif isinstance(stmt, ast.BlockStatement):
                self._hoist_var_only(stmt.body, env)
            elif isinstance(stmt, ast.IfStatement):
                self._hoist_var_only([stmt.consequent], env)
                if stmt.alternate is not None:
                    self._hoist_var_only([stmt.alternate], env)
            elif isinstance(stmt, (ast.WhileStatement, ast.DoWhileStatement, ast.ForStatement, ast.WithStatement)):
                self._hoist_var_only([stmt.body], env)

    def _bind_pattern(
        self,
        pat: ast.Pattern,
        val: Any,
        env: LexicalEnvironment,
        mode: str = "init",  # "var", "init", "assign"
    ) -> None:
        if isinstance(pat, ast.Identifier):
            if mode == "var":
                env.declare_var(pat.name, val)
            elif mode == "init":
                env.initialize_lexical(pat.name, val)
            else:
                env.set(pat.name, val, self)
            return

        if isinstance(pat, ast.AssignmentPattern):
            if is_undefined(val):
                val = self._eval_expr(pat.right, env)
            self._bind_pattern(pat.left, val, env, mode)
            return

        if isinstance(pat, ast.ArrayPattern):
            items = self.iterate(val)
            for idx, el in enumerate(pat.elements):
                if el is None:
                    continue
                if isinstance(el, ast.RestElement):
                    rest_arr = JSArray(items[idx:], prototype=self.array_prototype)
                    self._bind_pattern(el.argument, rest_arr, env, mode)
                    break
                el_val = items[idx] if idx < len(items) else UNDEFINED
                self._bind_pattern(el, el_val, env, mode)
            return

        if isinstance(pat, ast.ObjectPattern):
            if is_nullish(val):
                raise make_js_error("TypeError", f"Cannot destructure property of {val}", self, pat.location)
            obj = val if isinstance(val, JSObject) else self.box_primitive(val)
            used_keys: set[Any] = set()
            for prop in pat.properties:
                if isinstance(prop, ast.RestElement):
                    rest_obj = JSObject(prototype=self.object_prototype)
                    for k in obj.own_keys(include_symbols=True, enumerable_only=True):
                        if k not in used_keys:
                            rest_obj.define_own_property_value(k, obj.get(k, self))
                    self._bind_pattern(prop.argument, rest_obj, env, mode)
                else:
                    if prop.computed:
                        key = to_property_key(self._eval_expr(prop.key, env), self)
                    elif isinstance(prop.key, ast.Identifier):
                        key = prop.key.name
                    elif isinstance(prop.key, ast.Literal):
                        key = to_property_key(prop.key.value, self)
                    else:
                        key = to_property_key(self._eval_expr(prop.key, env), self)
                    used_keys.add(key)
                    prop_val = obj.get(key, self)
                    self._bind_pattern(prop.value, prop_val, env, mode)
            return

        if isinstance(pat, ast.MemberExpression):
            self._assign_member(pat, val, env)

    # --- Iteration Helpers ---

    def iterate(self, iterable: Any) -> List[Any]:
        """Collect all values from any JS iterable (Array, String, Map, Set, Generator, custom [Symbol.iterator])."""
        if isinstance(iterable, JSArray):
            return list(iterable._elements)
        if is_string(iterable):
            return list(iterable)
        if is_nullish(iterable):
            raise make_js_error("TypeError", f"{iterable} is not iterable", self)
        obj = iterable if isinstance(iterable, JSObject) else self.box_primitive(iterable)
        iter_fn = obj.get(SYM_ITERATOR, self)
        if not is_callable(iter_fn):
            raise make_js_error("TypeError", "Value is not iterable", self)
        iterator = iter_fn.call(obj, [], self)
        if not isinstance(iterator, JSObject):
            raise make_js_error("TypeError", "Iterator result is not an object", self)
        next_fn = iterator.get("next", self)
        items: List[Any] = []
        while True:
            step = next_fn.call(iterator, [], self)
            if not isinstance(step, JSObject):
                raise make_js_error("TypeError", "Iterator result is not an object", self)
            if to_boolean(step.get("done", self)):
                break
            items.append(step.get("value", self))
        return items

    # --- Function & Class Invocation ---

    def _create_function(self, node: Union[ast.FunctionDeclaration, ast.FunctionExpression], env: LexicalEnvironment) -> JSFunction:
        name = node.id.name if node.id else ""
        fn = JSFunction(
            name=name,
            params=node.params,
            body=node.body,
            closure_env=env,
            interpreter=self,
            is_arrow=False,
            is_async=node.is_async,
            is_generator=node.is_generator,
        )
        self.gc.track(fn)
        return fn

    def _create_class(
        self,
        name: str,
        super_expr: Optional[ast.Expression],
        body: ast.ClassBody,
        env: LexicalEnvironment,
    ) -> JSFunction:
        super_cls: Optional[Any] = None
        if super_expr is not None:
            super_cls = self._eval_expr(super_expr, env)
            if not is_null(super_cls) and not is_callable(super_cls):
                raise make_js_error("TypeError", "Class extends value is not a constructor or null", self, super_expr.location)

        super_proto = super_cls.get("prototype", self) if (super_cls is not None and not is_null(super_cls)) else self.object_prototype
        if super_cls is not None and is_null(super_cls):
            super_proto = None

        cls_proto = JSObject(prototype=super_proto)
        class_env = LexicalEnvironment(parent=env, is_var_scope=False)
        ctor_node: Optional[ast.MethodDefinition] = None
        instance_fields: List[ast.PropertyDefinition] = []
        private_fields: List[ast.PropertyDefinition] = []
        static_fields: List[ast.PropertyDefinition] = []
        static_private_fields: List[ast.PropertyDefinition] = []
        methods: List[ast.MethodDefinition] = []
        private_methods_list: List[ast.MethodDefinition] = []

        for member in body.body:
            if isinstance(member, ast.MethodDefinition):
                if member.kind == "constructor" and not member.static:
                    ctor_node = member
                elif member.is_private or isinstance(member.key, ast.PrivateIdentifier):
                    private_methods_list.append(member)
                else:
                    methods.append(member)
            elif isinstance(member, ast.PropertyDefinition):
                if member.static:
                    if member.is_private or isinstance(member.key, ast.PrivateIdentifier):
                        static_private_fields.append(member)
                    else:
                        static_fields.append(member)
                else:
                    if member.is_private or isinstance(member.key, ast.PrivateIdentifier):
                        private_fields.append(member)
                    else:
                        instance_fields.append(member)

        if ctor_node is not None:
            ctor = JSFunction(
                name=name,
                params=ctor_node.value.params,
                body=ctor_node.value.body,
                closure_env=class_env,
                interpreter=self,
                home_object=cls_proto,
                super_class=super_cls,
                is_class_constructor=True,
                class_fields=instance_fields,
            )
        else:
            if super_cls is not None and not is_null(super_cls):
                default_body = ast.BlockStatement(
                    body=[ast.ExpressionStatement(expression=ast.CallExpression(callee=ast.SuperExpression(), arguments=[ast.SpreadElement(argument=ast.Identifier(name="__args__"))]))]
                )
                params: List[ast.Pattern] = [ast.RestElement(argument=ast.Identifier(name="__args__"))]
            else:
                default_body = ast.BlockStatement(body=[])
                params = []
            ctor = JSFunction(
                name=name,
                params=params,
                body=default_body,
                closure_env=class_env,
                interpreter=self,
                home_object=cls_proto,
                super_class=super_cls,
                is_class_constructor=True,
                class_fields=instance_fields,
            )

        class_env.private_brand = ctor
        ctor.private_brand = ctor
        ctor.private_fields = private_fields
        ctor._private_slots[id(ctor)] = {}

        if super_cls is not None and isinstance(super_cls, JSObject):
            ctor.prototype = super_cls
        cls_proto.define_own_property_value("constructor", ctor, writable=True, enumerable=False, configurable=True)
        ctor.define_own_property_value("prototype", cls_proto, writable=False, enumerable=False, configurable=False)

        for m in methods:
            key = self._eval_property_key(m.key, m.computed, class_env)
            target = ctor if m.static else cls_proto
            home = ctor if m.static else cls_proto
            m_fn = JSFunction(
                name=str(key),
                params=m.value.params,
                body=m.value.body,
                closure_env=class_env,
                interpreter=self,
                is_async=m.value.is_async,
                is_generator=m.value.is_generator,
                home_object=home,
                super_class=super_cls,
            )
            m_fn.private_brand = ctor
            if m.kind in ("get", "set"):
                existing = target.get_own_property_descriptor(key)
                getter = m_fn if m.kind == "get" else (existing.getter if existing and existing.is_accessor else None)
                setter = m_fn if m.kind == "set" else (existing.setter if existing and existing.is_accessor else None)
                target.define_own_property(
                    key,
                    PropertyDescriptor(getter=getter, setter=setter, enumerable=False, configurable=True, is_accessor=True),
                    self,
                )
            else:
                target.define_own_property_value(key, m_fn, writable=True, enumerable=False, configurable=True)

        for pm in private_methods_list:
            pkey = pm.key.name  # type: ignore[attr-defined]
            home = ctor if pm.static else cls_proto
            pm_fn = JSFunction(
                name=pkey,
                params=pm.value.params,
                body=pm.value.body,
                closure_env=class_env,
                interpreter=self,
                is_async=pm.value.is_async,
                is_generator=pm.value.is_generator,
                home_object=home,
                super_class=super_cls,
            )
            pm_fn.private_brand = ctor
            if pm.static:
                if pm.kind in ("get", "set"):
                    g, s = ctor.static_private_accessors.get(pkey, (None, None))
                    ctor.static_private_accessors[pkey] = (pm_fn if pm.kind == "get" else g, pm_fn if pm.kind == "set" else s)
                else:
                    ctor.static_private_methods[pkey] = pm_fn
            else:
                if pm.kind in ("get", "set"):
                    g, s = ctor.private_accessors.get(pkey, (None, None))
                    ctor.private_accessors[pkey] = (pm_fn if pm.kind == "get" else g, pm_fn if pm.kind == "set" else s)
                else:
                    ctor.private_methods[pkey] = pm_fn

        for sf in static_fields:
            key = self._eval_property_key(sf.key, sf.computed, class_env)
            val = self._eval_expr(sf.value, class_env) if sf.value is not None else UNDEFINED
            ctor.define_own_property_value(key, val)

        for spf in static_private_fields:
            pkey = spf.key.name  # type: ignore[attr-defined]
            val = self._eval_expr(spf.value, class_env) if spf.value is not None else UNDEFINED
            ctor._private_slots[id(ctor)][pkey] = val

        self.gc.track(ctor)
        return ctor

    def _init_instance_fields(self, cls_fn: JSFunction, instance: JSObject, fn_env: LexicalEnvironment) -> None:
        for fld in cls_fn.class_fields:
            k = self._eval_property_key(fld.key, fld.computed, fn_env)
            v = self._eval_expr(fld.value, fn_env) if fld.value is not None else UNDEFINED
            instance.define_own_property_value(k, v)
        if cls_fn.private_fields or cls_fn.private_methods or cls_fn.private_accessors:
            slots = instance._private_slots.setdefault(id(cls_fn), {})
            for pfld in cls_fn.private_fields:
                pk = pfld.key.name  # type: ignore[attr-defined]
                pv = self._eval_expr(pfld.value, fn_env) if pfld.value is not None else UNDEFINED
                slots[pk] = pv

    def _get_private_member(self, obj_val: Any, pname: str, env: LexicalEnvironment, loc: Any = None) -> Any:
        brand = env.get_private_brand()
        if brand is None or not isinstance(obj_val, JSObject) or id(brand) not in obj_val._private_slots:
            raise make_js_error("TypeError", f"Cannot read private member {pname} from an object whose class did not declare it", self, loc)
        if obj_val is brand:
            if pname in brand._private_slots[id(brand)]:
                return brand._private_slots[id(brand)][pname]
            if pname in brand.static_private_methods:
                return brand.static_private_methods[pname]
            if pname in brand.static_private_accessors:
                g, _ = brand.static_private_accessors[pname]
                if g is None:
                    raise make_js_error("TypeError", f"{pname} was defined without a getter", self, loc)
                return g.call(obj_val, [], self)
        else:
            slots = obj_val._private_slots[id(brand)]
            if pname in slots:
                return slots[pname]
            if pname in brand.private_methods:
                return brand.private_methods[pname]
            if pname in brand.private_accessors:
                g, _ = brand.private_accessors[pname]
                if g is None:
                    raise make_js_error("TypeError", f"{pname} was defined without a getter", self, loc)
                return g.call(obj_val, [], self)
        raise make_js_error("TypeError", f"Cannot read private member {pname} from an object whose class did not declare it", self, loc)

    def _set_private_member(self, obj_val: Any, pname: str, value: Any, env: LexicalEnvironment, loc: Any = None) -> Any:
        brand = env.get_private_brand()
        if brand is None or not isinstance(obj_val, JSObject) or id(brand) not in obj_val._private_slots:
            raise make_js_error("TypeError", f"Cannot write private member {pname} to an object whose class did not declare it", self, loc)
        if obj_val is brand:
            if pname in brand._private_slots[id(brand)]:
                brand._private_slots[id(brand)][pname] = value
                return value
            if pname in brand.static_private_accessors:
                _, s = brand.static_private_accessors[pname]
                if s is None:
                    raise make_js_error("TypeError", f"{pname} was defined without a setter", self, loc)
                s.call(obj_val, [value], self)
                return value
            if pname in brand.static_private_methods:
                raise make_js_error("TypeError", f"Private method '{pname}' is not writable", self, loc)
        else:
            slots = obj_val._private_slots[id(brand)]
            if pname in slots:
                slots[pname] = value
                return value
            if pname in brand.private_accessors:
                _, s = brand.private_accessors[pname]
                if s is None:
                    raise make_js_error("TypeError", f"{pname} was defined without a setter", self, loc)
                s.call(obj_val, [value], self)
                return value
            if pname in brand.private_methods:
                raise make_js_error("TypeError", f"Private method '{pname}' is not writable", self, loc)
        raise make_js_error("TypeError", f"Cannot write private member {pname} to an object whose class did not declare it", self, loc)

    def _bind_function_params(self, fn: JSFunction, args: List[Any], fn_env: LexicalEnvironment) -> None:
        if not fn.is_arrow:
            arg_obj = JSArray(args, prototype=self.array_prototype)
            fn_env.declare_var("arguments", arg_obj)
        for idx, param in enumerate(fn.params):
            if isinstance(param, ast.RestElement):
                rest_arr = JSArray(args[idx:], prototype=self.array_prototype)
                self._bind_pattern(param.argument, rest_arr, fn_env, mode="init")
                break
            val = args[idx] if idx < len(args) else UNDEFINED
            self._bind_pattern(param, val, fn_env, mode="init")

    def invoke_js_function(self, fn: JSFunction, this_arg: Any, args: List[Any]) -> Any:
        if not fn.is_generator and not fn.is_async and len(self.call_stack) >= 120:
            raise make_js_error("RangeError", "Maximum call stack size exceeded", self)

        effective_this = UNSET if fn.is_arrow else this_arg
        if not fn.is_arrow and is_undefined(this_arg):
            effective_this = self.global_object

        fn_env = LexicalEnvironment(
            parent=fn.closure_env,
            is_var_scope=True,
            this_binding=effective_this,
            home_object=fn.home_object,
            super_class=fn.super_class,
            is_async_gen=(fn.is_async and fn.is_generator),
        )
        self._bind_function_params(fn, args, fn_env)

        if fn.is_async and fn.is_generator:
            py_gen = self._run_generator_body(fn, fn_env)
            return JSAsyncGenerator(py_gen, self)

        if fn.is_generator:
            py_gen = self._run_generator_body(fn, fn_env)
            return JSGenerator(py_gen, self)

        if fn.is_async:
            return self._run_async_function(fn, fn_env)

        frame_name = fn.name or "<anonymous>"
        self.call_stack.append(frame_name)
        try:
            if fn.is_expression_body:
                return self._eval_expr(fn.body, fn_env)  # type: ignore[arg-type]
            assert isinstance(fn.body, ast.BlockStatement)
            self._hoist_declarations(fn.body.body, fn_env)
            try:
                for s in fn.body.body:
                    self._exec_stmt(s, fn_env)
            except ReturnSignal as ret:
                return ret.value
            return UNDEFINED
        except RecursionError:
            raise make_js_error("RangeError", "Maximum call stack size exceeded", self)
        finally:
            self.call_stack.pop()

    def construct_js_function(self, fn: JSFunction, args: List[Any], new_target: Any) -> Any:
        if len(self.call_stack) >= 120:
            raise make_js_error("RangeError", "Maximum call stack size exceeded", self)

        proto = new_target.get("prototype", self) if isinstance(new_target, JSObject) else fn.get("prototype", self)
        if not isinstance(proto, JSObject):
            proto = self.object_prototype
        instance = JSObject(prototype=proto)
        self.gc.track(instance)
        fn_env = LexicalEnvironment(
            parent=fn.closure_env,
            is_var_scope=True,
            this_binding=instance,
            home_object=fn.home_object,
            super_class=fn.super_class,
            active_constructor=fn,
        )
        self._bind_function_params(fn, args, fn_env)

        # Initialize instance class fields before constructor body (or after super() if derived, handled in super())
        if fn.super_class is None or is_null(fn.super_class):
            self._init_instance_fields(fn, instance, fn_env)

        self.call_stack.append(f"new {fn.name or '<anonymous>'}")
        try:
            assert isinstance(fn.body, ast.BlockStatement)
            self._hoist_declarations(fn.body.body, fn_env)
            try:
                for s in fn.body.body:
                    self._exec_stmt(s, fn_env)
            except ReturnSignal as ret:
                if isinstance(ret.value, JSObject):
                    return ret.value
            # If derived class didn't have fields initialized yet, ensure they exist
            return fn_env.this_binding
        finally:
            self.call_stack.pop()

    # --- Async & Generator Execution ---

    def _run_generator_body(self, fn: JSFunction, fn_env: LexicalEnvironment) -> Generator[Any, Any, Any]:
        assert isinstance(fn.body, ast.BlockStatement)
        self._hoist_declarations(fn.body.body, fn_env)
        try:
            for s in fn.body.body:
                yield from self._exec_stmt_gen(s, fn_env)
        except ReturnSignal as ret:
            return ret.value
        return UNDEFINED

    def _run_async_function(self, fn: JSFunction, fn_env: LexicalEnvironment) -> JSPromise:
        outer = JSPromise(self)

        def async_coro() -> Generator[Any, Any, Any]:
            if fn.is_expression_body:
                val = yield from self._eval_expr_gen(fn.body, fn_env)  # type: ignore[arg-type]
                return val
            assert isinstance(fn.body, ast.BlockStatement)
            self._hoist_declarations(fn.body.body, fn_env)
            try:
                for s in fn.body.body:
                    yield from self._exec_stmt_gen(s, fn_env)
            except ReturnSignal as ret:
                return ret.value
            return UNDEFINED

        gen = async_coro()

        def step(send_val: Any = None, is_throw: bool = False, err_val: Any = None) -> None:
            try:
                if is_throw:
                    yielded = gen.throw(JSErrorException(err_val))
                elif send_val is None:
                    yielded = next(gen)
                else:
                    yielded = gen.send(send_val)
            except StopIteration as stop:
                outer.resolve(stop.value if stop.value is not None else UNDEFINED)
                return
            except JSErrorException as exc:
                outer.reject(exc.js_value)
                return

            if isinstance(yielded, _AwaitMarker):
                awaited = yielded.value
                p = awaited if isinstance(awaited, JSPromise) else self._resolved_promise(awaited)
                p.then(
                    JSNativeFunction("ok", lambda t, a, i: step(a[0] if a else UNDEFINED) or UNDEFINED, 1),
                    JSNativeFunction("err", lambda t, a, i: step(is_throw=True, err_val=a[0] if a else UNDEFINED) or UNDEFINED, 1),
                )

        step()
        return outer

    def _resolved_promise(self, val: Any) -> JSPromise:
        p = JSPromise(self)
        p.resolve(val)
        return p

    # --- Statement Execution (Sync) ---

    def _exec_stmt(self, stmt: ast.Statement, env: LexicalEnvironment) -> Any:
        self._tick_execution_budget()
        if isinstance(stmt, (ast.EmptyStatement, ast.DebuggerStatement, ast.FunctionDeclaration)):
            return UNDEFINED

        if isinstance(stmt, ast.BlockStatement):
            block_env = LexicalEnvironment(parent=env, is_var_scope=False)
            self._hoist_declarations(stmt.body, block_env)
            last: Any = UNDEFINED
            for s in stmt.body:
                last = self._exec_stmt(s, block_env)
            return last

        if isinstance(stmt, ast.ExpressionStatement):
            return self._eval_expr(stmt.expression, env)

        if isinstance(stmt, ast.VariableDeclaration):
            for decl in stmt.declarations:
                val = self._eval_expr(decl.init, env) if decl.init is not None else UNDEFINED
                mode = "var" if stmt.kind == "var" else "init"
                self._bind_pattern(decl.id, val, env, mode=mode)
            return UNDEFINED

        if isinstance(stmt, ast.ClassDeclaration):
            name = stmt.id.name if stmt.id else ""
            cls = self._create_class(name, stmt.super_class, stmt.body, env)
            if stmt.id is not None:
                env.initialize_lexical(name, cls)
            return UNDEFINED

        if isinstance(stmt, ast.IfStatement):
            if to_boolean(self._eval_expr(stmt.test, env)):
                return self._exec_stmt(stmt.consequent, env)
            if stmt.alternate is not None:
                return self._exec_stmt(stmt.alternate, env)
            return UNDEFINED

        if isinstance(stmt, ast.WithStatement):
            if self._strict_mode:
                raise make_js_error('SyntaxError', 'Strict mode code may not include a with statement', self, stmt.location)
            obj_val = self._eval_expr(stmt.object, env)
            if is_nullish(obj_val):
                raise make_js_error('TypeError', 'Cannot convert undefined or null to object', self, stmt.location)
            with_obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
            with_env = LexicalEnvironment(parent=env, is_var_scope=False, with_object=with_obj)
            return self._exec_stmt(stmt.body, with_env)

        if isinstance(stmt, ast.WhileStatement):
            last = UNDEFINED
            while to_boolean(self._eval_expr(stmt.test, env)):
                try:
                    last = self._exec_stmt(stmt.body, env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                    continue
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
            return last

        if isinstance(stmt, ast.DoWhileStatement):
            last = UNDEFINED
            while True:
                try:
                    last = self._exec_stmt(stmt.body, env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
                if not to_boolean(self._eval_expr(stmt.test, env)):
                    break
            return last

        if isinstance(stmt, ast.ForStatement):
            for_env = LexicalEnvironment(parent=env, is_var_scope=False)
            if isinstance(stmt.init, ast.VariableDeclaration):
                if stmt.init.kind in ("let", "const"):
                    for d in stmt.init.declarations:
                        for n in self._pattern_names(d.id):
                            for_env.declare_lexical_uninitialized(n, is_const=(stmt.init.kind == "const"))
                self._exec_stmt(stmt.init, for_env)
            elif stmt.init is not None:
                self._eval_expr(stmt.init, for_env)

            last = UNDEFINED
            while True:
                if stmt.test is not None and not to_boolean(self._eval_expr(stmt.test, for_env)):
                    break
                # Per-iteration lexical environment for `let`/`const` closures!
                iter_env = LexicalEnvironment(parent=for_env, is_var_scope=False)
                for k, v in for_env.bindings.items():
                    if k not in for_env.consts:
                        iter_env.bindings[k] = v
                try:
                    last = self._exec_stmt(stmt.body, iter_env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
                # Copy back mutations if `let`
                for k in for_env.bindings:
                    if k in iter_env.bindings and k not in for_env.consts:
                        for_env.bindings[k] = iter_env.bindings[k]
                if stmt.update is not None:
                    self._eval_expr(stmt.update, for_env)
            return last

        if isinstance(stmt, ast.ForInStatement):
            target = self._eval_expr(stmt.right, env)
            if is_nullish(target):
                return UNDEFINED
            obj = target if isinstance(target, JSObject) else self.box_primitive(target)
            keys: List[str] = []
            cur: Optional[JSObject] = obj
            seen: set[str] = set()
            while cur is not None:
                for k in cur.own_keys(include_symbols=False, enumerable_only=True):
                    sk = str(k)
                    if sk not in seen:
                        seen.add(sk)
                        keys.append(sk)
                cur = cur.prototype
            return self._exec_for_iter(stmt.left, keys, stmt.body, env)

        if isinstance(stmt, ast.ForOfStatement):
            right = self._eval_expr(stmt.right, env)
            items = self.iterate(right)
            return self._exec_for_iter(stmt.left, items, stmt.body, env)

        if isinstance(stmt, ast.SwitchStatement):
            disc = self._eval_expr(stmt.discriminant, env)
            sw_env = LexicalEnvironment(parent=env, is_var_scope=False)
            matched = False
            default_idx = -1
            for idx, c in enumerate(stmt.cases):
                if c.test is None:
                    default_idx = idx
                elif not matched and strict_equals(disc, self._eval_expr(c.test, sw_env)):
                    matched = True
                if matched:
                    try:
                        for s in c.consequent:
                            self._exec_stmt(s, sw_env)
                    except BreakSignal as b:
                        if b.label is not None:
                            raise
                        return UNDEFINED
            if not matched and default_idx >= 0:
                try:
                    for c in stmt.cases[default_idx:]:
                        for s in c.consequent:
                            self._exec_stmt(s, sw_env)
                except BreakSignal as b:
                    if b.label is not None:
                        raise
            return UNDEFINED

        if isinstance(stmt, ast.LabeledStatement):
            try:
                return self._exec_stmt(stmt.body, env)
            except BreakSignal as b:
                if b.label == stmt.label.name:
                    return UNDEFINED
                raise

        if isinstance(stmt, ast.BreakStatement):
            raise BreakSignal(stmt.label.name if stmt.label else None)

        if isinstance(stmt, ast.ContinueStatement):
            raise ContinueSignal(stmt.label.name if stmt.label else None)

        if isinstance(stmt, ast.ReturnStatement):
            val = self._eval_expr(stmt.argument, env) if stmt.argument is not None else UNDEFINED
            raise ReturnSignal(val)

        if isinstance(stmt, ast.ThrowStatement):
            val = self._eval_expr(stmt.argument, env)
            raise JSErrorException(val, location=stmt.location, stack_frames=list(reversed(self.call_stack)))

        if isinstance(stmt, ast.TryStatement):
            try:
                return self._exec_stmt(stmt.block, env)
            except JSErrorException as exc:
                if stmt.handler is not None:
                    catch_env = LexicalEnvironment(parent=env, is_var_scope=False)
                    if stmt.handler.param is not None:
                        for n in self._pattern_names(stmt.handler.param):
                            catch_env.declare_lexical_uninitialized(n)
                        self._bind_pattern(stmt.handler.param, exc.js_value, catch_env, mode="init")
                    return self._exec_stmt(stmt.handler.body, catch_env)
                raise
            finally:
                if stmt.finalizer is not None:
                    self._exec_stmt(stmt.finalizer, env)

        return UNDEFINED

    def _exec_for_iter(
        self,
        left: Union[ast.VariableDeclaration, ast.Pattern, ast.Expression],
        items: List[Any],
        body: ast.Statement,
        env: LexicalEnvironment,
    ) -> Any:
        last: Any = UNDEFINED
        for item in items:
            iter_env = LexicalEnvironment(parent=env, is_var_scope=False)
            if isinstance(left, ast.VariableDeclaration):
                decl = left.declarations[0]
                if left.kind in ("let", "const"):
                    for n in self._pattern_names(decl.id):
                        iter_env.declare_lexical_uninitialized(n, is_const=(left.kind == "const"))
                    self._bind_pattern(decl.id, item, iter_env, mode="init")
                else:
                    self._bind_pattern(decl.id, item, iter_env, mode="var")
            else:
                self._bind_pattern(left, item, iter_env, mode="assign")  # type: ignore[arg-type]
            try:
                last = self._exec_stmt(body, iter_env)
            except ContinueSignal as c:
                if c.label is not None:
                    raise
                continue
            except BreakSignal as b:
                if b.label is not None:
                    raise
                break
        return last

    # --- Expression Evaluation (Sync) ---

    def _eval_property_key(self, key: ast.Expression, computed: bool, env: LexicalEnvironment) -> Any:
        if computed:
            return to_property_key(self._eval_expr(key, env), self)
        if isinstance(key, ast.Identifier):
            return key.name
        if isinstance(key, ast.Literal):
            return to_property_key(key.value, self)
        return to_property_key(self._eval_expr(key, env), self)

    def _eval_expr(self, expr: ast.Expression, env: LexicalEnvironment) -> Any:
        self._tick_execution_budget()
        if isinstance(expr, ast.Literal):
            if expr.kind == "number":
                return float(expr.value)
            if expr.kind == "bigint":
                return JSBigInt(int(expr.value))
            if expr.kind == "string":
                return str(expr.value)
            if expr.kind == "boolean":
                return bool(expr.value)
            if expr.kind == "null":
                return NULL
            if expr.kind == "regex":
                return JSRegExp(expr.regex_pattern or "", expr.regex_flags or "", prototype=self.regexp_prototype)

        if isinstance(expr, ast.Identifier):
            if expr.name == "undefined" and not env._find_env("undefined"):
                return UNDEFINED
            return env.get(expr.name, self)

        if isinstance(expr, ast.ThisExpression):
            return env.get_this(self)

        if isinstance(expr, ast.TemplateLiteral):
            parts = [expr.quasis[0]]
            for idx, sub in enumerate(expr.expressions):
                parts.append(to_string(self._eval_expr(sub, env), self))
                parts.append(expr.quasis[idx + 1])
            return "".join(parts)

        if isinstance(expr, ast.TaggedTemplateExpression):
            tag = self._eval_expr(expr.tag, env)
            if not is_callable(tag):
                raise make_js_error("TypeError", "Tag is not a function", self, expr.location)
            strings_arr = JSArray(list(expr.quasi.quasis), prototype=self.array_prototype)
            strings_arr.define_own_property_value("raw", JSArray(list(expr.quasi.quasis), prototype=self.array_prototype))
            args: List[Any] = [strings_arr] + [self._eval_expr(e, env) for e in expr.quasi.expressions]
            return tag.call(UNDEFINED, args, self)

        if isinstance(expr, ast.ArrayExpression):
            elems: List[Any] = []
            for el in expr.elements:
                if el is None:
                    elems.append(UNDEFINED)
                elif isinstance(el, ast.SpreadElement):
                    elems.extend(self.iterate(self._eval_expr(el.argument, env)))
                else:
                    elems.append(self._eval_expr(el, env))
            arr = JSArray(elems, prototype=self.array_prototype)
            self.gc.track(arr)
            return arr

        if isinstance(expr, ast.ObjectExpression):
            obj = JSObject(prototype=self.object_prototype)
            self.gc.track(obj)
            for p in expr.properties:
                if isinstance(p, ast.SpreadElement):
                    src = self._eval_expr(p.argument, env)
                    if not is_nullish(src):
                        src_obj = src if isinstance(src, JSObject) else self.box_primitive(src)
                        for k in src_obj.own_keys(include_symbols=True, enumerable_only=True):
                            obj.define_own_property_value(k, src_obj.get(k, self))
                else:
                    key = self._eval_property_key(p.key, p.computed, env)
                    val = self._eval_expr(p.value, env)
                    if p.kind in ("get", "set"):
                        existing = obj.get_own_property_descriptor(key)
                        getter = val if p.kind == "get" else (existing.getter if existing and existing.is_accessor else None)
                        setter = val if p.kind == "set" else (existing.setter if existing and existing.is_accessor else None)
                        obj.define_own_property(
                            key,
                            PropertyDescriptor(getter=getter, setter=setter, enumerable=True, configurable=True, is_accessor=True),
                            self,
                        )
                    else:
                        if isinstance(val, JSFunction) and p.method:
                            val.home_object = obj
                        obj.define_own_property_value(key, val)
            return obj

        if isinstance(expr, ast.FunctionExpression):
            return self._create_function(expr, env)

        if isinstance(expr, ast.ArrowFunctionExpression):
            fn = JSFunction(
                name="",
                params=expr.params,
                body=expr.body,
                closure_env=env,
                interpreter=self,
                is_arrow=True,
                is_async=expr.is_async,
                is_expression_body=expr.expression,
            )
            self.gc.track(fn)
            return fn

        if isinstance(expr, ast.ClassExpression):
            return self._create_class(expr.id.name if expr.id else "", expr.super_class, expr.body, env)

        if isinstance(expr, ast.UnaryExpression):
            return self._eval_unary(expr, env)

        if isinstance(expr, ast.UpdateExpression):
            return self._eval_update(expr, env)

        if isinstance(expr, ast.BinaryExpression):
            return self._eval_binary(expr, env)

        if isinstance(expr, ast.LogicalExpression):
            return self._eval_logical(expr, env)

        if isinstance(expr, ast.AssignmentExpression):
            return self._eval_assignment(expr, env)

        if isinstance(expr, ast.ConditionalExpression):
            test = self._eval_expr(expr.test, env)
            return self._eval_expr(expr.consequent if to_boolean(test) else expr.alternate, env)

        if isinstance(expr, ast.SequenceExpression):
            res: Any = UNDEFINED
            for sub in expr.expressions:
                res = self._eval_expr(sub, env)
            return res

        if isinstance(expr, ast.MemberExpression):
            return self._eval_member(expr, env)[1]

        if isinstance(expr, ast.CallExpression):
            return self._eval_call(expr, env)

        if isinstance(expr, ast.NewExpression):
            callee = self._eval_expr(expr.callee, env)
            if not is_callable(callee):
                raise make_js_error("TypeError", "Value is not a constructor", self, expr.location)
            args = self._eval_args(expr.arguments, env)
            return callee.construct(args, self, callee)

        if isinstance(expr, ast.ImportExpression):
            spec = to_string(self._eval_expr(expr.source, env), self)
            return self.module_loader.dynamic_import(spec, self.current_file)

        return UNDEFINED

    def _eval_args(self, arg_nodes: List[Union[ast.Expression, ast.SpreadElement]], env: LexicalEnvironment) -> List[Any]:
        args: List[Any] = []
        for a in arg_nodes:
            if isinstance(a, ast.SpreadElement):
                args.extend(self.iterate(self._eval_expr(a.argument, env)))
            else:
                args.append(self._eval_expr(a, env))
        return args

    def _eval_member(self, expr: ast.MemberExpression, env: LexicalEnvironment) -> Tuple[Any, Any]:
        if isinstance(expr.object, ast.SuperExpression):
            home, super_cls = env.get_super_info()
            this_val = env.get_this(self)
            base = home.prototype if isinstance(home, JSObject) and home.prototype is not None else super_cls
            key = to_property_key(self._eval_expr(expr.property, env), self) if expr.computed else expr.property.name  # type: ignore[attr-defined]
            if isinstance(base, JSObject):
                return this_val, base.get(key, self, receiver=this_val if isinstance(this_val, JSObject) else None)
            return this_val, UNDEFINED

        obj_val = self._eval_expr(expr.object, env)
        if expr.optional and is_nullish(obj_val):
            return UNDEFINED, UNDEFINED
        if is_nullish(obj_val):
            raise make_js_error("TypeError", f"Cannot read properties of {obj_val}", self, expr.location)
        if not expr.computed and isinstance(expr.property, ast.PrivateIdentifier):
            return obj_val, self._get_private_member(obj_val, expr.property.name, env, expr.location)
        key = to_property_key(self._eval_expr(expr.property, env), self) if expr.computed else expr.property.name  # type: ignore[attr-defined]
        if is_string(obj_val):
            if key == "length":
                return obj_val, float(utf16_len(obj_val))
            if isinstance(key, str) and key.isdigit():
                u = utf16_unit_at(obj_val, int(key))
                if u is not None:
                    return obj_val, u
            return obj_val, self.string_prototype.get(key, self)
        obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
        return obj, obj.get(key, self)

    def _eval_call(self, expr: ast.CallExpression, env: LexicalEnvironment) -> Any:
        # super(...) call inside derived constructor
        if isinstance(expr.callee, ast.SuperExpression):
            _, super_cls = env.get_super_info()
            if not is_callable(super_cls):
                raise make_js_error("TypeError", "super() called outside derived constructor", self, expr.location)
            args = self._eval_args(expr.arguments, env)
            this_val = env.get_this(self)
            if isinstance(super_cls, JSFunction):
                super_env = LexicalEnvironment(
                    parent=super_cls.closure_env,
                    is_var_scope=True,
                    this_binding=this_val,
                    home_object=super_cls.home_object,
                    super_class=super_cls.super_class,
                    active_constructor=super_cls,
                )
                self._bind_function_params(super_cls, args, super_env)
                if (super_cls.super_class is None or is_null(super_cls.super_class)) and isinstance(this_val, JSObject):
                    self._init_instance_fields(super_cls, this_val, super_env)
                assert isinstance(super_cls.body, ast.BlockStatement)
                self._hoist_declarations(super_cls.body.body, super_env)
                try:
                    for s in super_cls.body.body:
                        self._exec_stmt(s, super_env)
                except ReturnSignal as ret:
                    if isinstance(ret.value, JSObject):
                        env.this_binding = ret.value
            else:
                res = super_cls.construct(args, self, super_cls)
                if isinstance(res, JSObject):
                    env.this_binding = res
            if env.active_constructor is not None and isinstance(env.this_binding, JSObject):
                self._init_instance_fields(env.active_constructor, env.this_binding, env)
            return env.this_binding

        if isinstance(expr.callee, ast.MemberExpression):
            receiver, fn = self._eval_member(expr.callee, env)
            if expr.optional and is_nullish(fn):
                return UNDEFINED
        else:
            receiver = UNDEFINED
            fn = self._eval_expr(expr.callee, env)
            if expr.optional and is_nullish(fn):
                return UNDEFINED
            if (
                isinstance(expr.callee, ast.Identifier)
                and expr.callee.name == "eval"
                and fn is getattr(self, "eval_fn", None)
            ):
                args = self._eval_args(expr.arguments, env)
                if not args:
                    return UNDEFINED
                if not is_string(args[0]):
                    return args[0]
                return self.eval_script(args[0], env, strict_caller=self._strict_mode)

        if not is_callable(fn):
            raise make_js_error("TypeError", f"{js_typeof(fn)} is not a function", self, expr.location)
        args = self._eval_args(expr.arguments, env)
        return fn.call(receiver, args, self)

    def _eval_unary(self, expr: ast.UnaryExpression, env: LexicalEnvironment) -> Any:
        op = expr.operator
        if op == "typeof":
            if isinstance(expr.argument, ast.Identifier):
                if expr.argument.name == "undefined" and not env._find_env("undefined"):
                    return "undefined"
                if not env._find_env(expr.argument.name):
                    return "undefined"
                return js_typeof(env.get(expr.argument.name, self))
            return js_typeof(self._eval_expr(expr.argument, env))

        if op == "delete":
            if isinstance(expr.argument, ast.MemberExpression):
                obj_val = self._eval_expr(expr.argument.object, env)
                if is_nullish(obj_val):
                    raise make_js_error("TypeError", f"Cannot delete property of {obj_val}", self, expr.location)
                key = to_property_key(self._eval_expr(expr.argument.property, env), self) if expr.argument.computed else expr.argument.property.name  # type: ignore[attr-defined]
                if isinstance(obj_val, JSObject):
                    deleted = obj_val.delete_property(key)
                    if not deleted and self._strict_mode:
                        raise make_js_error("TypeError", f"Cannot delete property '{key}' of object", self, expr.location)
                    return deleted
                return True
            return True

        val = self._eval_expr(expr.argument, env)
        if op == "void":
            return UNDEFINED
        if op == "!":
            return not to_boolean(val)
        if op == "+":
            return to_number(val, self)
        if op == "-":
            if is_bigint(val):
                return JSBigInt(-val.value)
            return -to_number(val, self)
        if op == "~":
            if is_bigint(val):
                return JSBigInt(~val.value)
            return float(~to_int32(val, self))
        return UNDEFINED

    def _eval_update(self, expr: ast.UpdateExpression, env: LexicalEnvironment) -> Any:
        delta = 1 if expr.operator == "++" else -1
        if isinstance(expr.argument, ast.Identifier):
            old_raw = env.get(expr.argument.name, self)
            if is_bigint(old_raw):
                new_val: Any = JSBigInt(old_raw.value + delta)
                env.set(expr.argument.name, new_val, self)
                return new_val if expr.prefix else old_raw
            old_num = to_number(old_raw, self)
            new_num = old_num + delta
            env.set(expr.argument.name, new_num, self)
            return new_num if expr.prefix else old_num
        if isinstance(expr.argument, ast.MemberExpression):
            obj_val = self._eval_expr(expr.argument.object, env)
            if not expr.argument.computed and isinstance(expr.argument.property, ast.PrivateIdentifier):
                pname = expr.argument.property.name
                old_num = to_number(self._get_private_member(obj_val, pname, env, expr.location), self)
                new_num = old_num + delta
                self._set_private_member(obj_val, pname, new_num, env, expr.location)
                return new_num if expr.prefix else old_num
            key = to_property_key(self._eval_expr(expr.argument.property, env), self) if expr.argument.computed else expr.argument.property.name  # type: ignore[attr-defined]
            obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
            old_num = to_number(obj.get(key, self), self)
            new_num = old_num + delta
            obj.set(key, new_num, self)
            return new_num if expr.prefix else old_num
        raise make_js_error("ReferenceError", "Invalid left-hand side expression in update operation", self, expr.location)

    def _eval_binary(self, expr: ast.BinaryExpression, env: LexicalEnvironment) -> Any:
        op = expr.operator
        if op == "in" and isinstance(expr.left, ast.PrivateIdentifier):
            right = self._eval_expr(expr.right, env)
            if not isinstance(right, JSObject):
                raise make_js_error("TypeError", "Cannot use 'in' operator to search for private field in non-object", self, expr.location)
            brand = env.get_private_brand()
            if brand is None or id(brand) not in right._private_slots:
                return False
            pname = expr.left.name
            if right is brand:
                return (
                    pname in brand._private_slots[id(brand)]
                    or pname in brand.static_private_methods
                    or pname in brand.static_private_accessors
                )
            return (
                pname in right._private_slots[id(brand)]
                or pname in brand.private_methods
                or pname in brand.private_accessors
            )
        left = self._eval_expr(expr.left, env)
        right = self._eval_expr(expr.right, env)

        if op == "===":
            return strict_equals(left, right)
        if op == "!==":
            return not strict_equals(left, right)
        if op == "==":
            return abstract_equals(left, right, self)
        if op == "!=":
            return not abstract_equals(left, right, self)

        if op == "in":
            if not isinstance(right, JSObject):
                raise make_js_error("TypeError", "Cannot use 'in' operator to search for property in non-object", self, expr.location)
            return right.has_property(to_property_key(left, self))

        if op == "instanceof":
            if not is_callable(right):
                raise make_js_error("TypeError", "Right-hand side of 'instanceof' is not callable", self, expr.location)
            has_inst = right.get(SYM_HAS_INSTANCE, self)
            if is_callable(has_inst):
                return to_boolean(has_inst.call(right, [left], self))
            if not isinstance(left, JSObject):
                return False
            target_proto = right.get("prototype", self)
            if not isinstance(target_proto, JSObject):
                return False
            cur = left.prototype
            while cur is not None:
                if cur is target_proto:
                    return True
                cur = cur.prototype
            return False

        if op == "+":
            lp = to_primitive(left, "default", self)
            rp = to_primitive(right, "default", self)
            if is_string(lp) or is_string(rp):
                return to_string(lp, self) + to_string(rp, self)
            if is_bigint(lp) and is_bigint(rp):
                return JSBigInt(lp.value + rp.value)
            if is_bigint(lp) or is_bigint(rp):
                raise make_js_error("TypeError", "Cannot mix BigInt and other types, use explicit conversions", self, expr.location)
            return to_number(lp, self) + to_number(rp, self)

        if op in ("-", "*", "/", "%", "**"):
            if is_bigint(left) and is_bigint(right):
                a, b = left.value, right.value
                if op == "-":
                    return JSBigInt(a - b)
                if op == "*":
                    return JSBigInt(a * b)
                if op == "/":
                    if b == 0:
                        raise make_js_error("RangeError", "Division by zero", self, expr.location)
                    return JSBigInt(int(a / b))
                if op == "%":
                    if b == 0:
                        raise make_js_error("RangeError", "Division by zero", self, expr.location)
                    return JSBigInt(a - int(a / b) * b)
                if op == "**":
                    if b < 0:
                        raise make_js_error("RangeError", "Exponent must be positive", self, expr.location)
                    return JSBigInt(a**b)
            ln = to_number(left, self)
            rn = to_number(right, self)
            if op == "-":
                return ln - rn
            if op == "*":
                return ln * rn
            if op == "/":
                if rn == 0.0:
                    if math.isnan(ln) or ln == 0.0:
                        return float("nan")
                    sign = 1.0 if (ln > 0) == (math.copysign(1.0, rn) > 0) else -1.0
                    return sign * float("inf")
                return ln / rn
            if op == "%":
                if rn == 0.0 or math.isnan(ln) or math.isnan(rn) or math.isinf(ln):
                    return float("nan")
                return math.fmod(ln, rn)
            if op == "**":
                if math.isnan(rn):
                    return float("nan")
                try:
                    return float(ln**rn)
                except ZeroDivisionError:
                    return float("inf")

        if op in ("<", "<=", ">", ">="):
            lp = to_primitive(left, "number", self)
            rp = to_primitive(right, "number", self)
            if is_string(lp) and is_string(rp):
                if op == "<":
                    return lp < rp
                if op == "<=":
                    return lp <= rp
                if op == ">":
                    return lp > rp
                return lp >= rp
            if is_bigint(lp) and is_bigint(rp):
                if op == "<":
                    return lp.value < rp.value
                if op == "<=":
                    return lp.value <= rp.value
                if op == ">":
                    return lp.value > rp.value
                return lp.value >= rp.value
            ln = to_number(lp, self)
            rn = to_number(rp, self)
            if math.isnan(ln) or math.isnan(rn):
                return False
            if op == "<":
                return ln < rn
            if op == "<=":
                return ln <= rn
            if op == ">":
                return ln > rn
            return ln >= rn

        if op in ("&", "|", "^", "<<", ">>", ">>>"):
            if is_bigint(left) and is_bigint(right):
                a, b = left.value, right.value
                if op == "&":
                    return JSBigInt(a & b)
                if op == "|":
                    return JSBigInt(a | b)
                if op == "^":
                    return JSBigInt(a ^ b)
                if op == "<<":
                    return JSBigInt(a << b)
                if op == ">>":
                    return JSBigInt(a >> b)
            li = to_int32(left, self)
            ri = to_int32(right, self)
            if op == "&":
                return float(li & ri)
            if op == "|":
                return float(li | ri)
            if op == "^":
                return float(li ^ ri)
            shift = to_uint32(right, self) & 0x1F
            if op == "<<":
                res = (li << shift) & 0xFFFFFFFF
                return float(res - 2**32 if res >= 2**31 else res)
            if op == ">>":
                return float(li >> shift)
            if op == ">>>":
                return float(to_uint32(left, self) >> shift)

        return UNDEFINED

    def _eval_logical(self, expr: ast.LogicalExpression, env: LexicalEnvironment) -> Any:
        left = self._eval_expr(expr.left, env)
        if expr.operator == "&&":
            return self._eval_expr(expr.right, env) if to_boolean(left) else left
        if expr.operator == "||":
            return left if to_boolean(left) else self._eval_expr(expr.right, env)
        if expr.operator == "??":
            return self._eval_expr(expr.right, env) if is_nullish(left) else left
        return UNDEFINED

    def _assign_member(self, member: ast.MemberExpression, value: Any, env: LexicalEnvironment) -> Any:
        obj_val = self._eval_expr(member.object, env)
        if is_nullish(obj_val):
            raise make_js_error("TypeError", f"Cannot set properties of {obj_val}", self, member.location)
        if not member.computed and isinstance(member.property, ast.PrivateIdentifier):
            return self._set_private_member(obj_val, member.property.name, value, env, member.location)
        key = to_property_key(self._eval_expr(member.property, env), self) if member.computed else member.property.name  # type: ignore[attr-defined]
        if isinstance(obj_val, JSObject):
            obj_val.set(key, value, self)
        return value

    def _eval_assignment(self, expr: ast.AssignmentExpression, env: LexicalEnvironment) -> Any:
        op = expr.operator
        if op == "=":
            val = self._eval_expr(expr.right, env)
            if isinstance(expr.left, ast.Identifier):
                env.set(expr.left.name, val, self)
            elif isinstance(expr.left, ast.MemberExpression):
                self._assign_member(expr.left, val, env)
            else:
                self._bind_pattern(expr.left, val, env, mode="assign")  # type: ignore[arg-type]
            return val

        # Compound / Logical assignment
        if isinstance(expr.left, ast.Identifier):
            cur = env.get(expr.left.name, self)
            if op in ("&&=", "||=", "??="):
                should_assign = (
                    (op == "&&=" and to_boolean(cur))
                    or (op == "||=" and not to_boolean(cur))
                    or (op == "??=" and is_nullish(cur))
                )
                if not should_assign:
                    return cur
                new_val = self._eval_expr(expr.right, env)
            else:
                bin_op = op[:-1]
                new_val = self._eval_binary(
                    ast.BinaryExpression(operator=bin_op, left=ast.Identifier(name=expr.left.name), right=expr.right),
                    env,
                )
            env.set(expr.left.name, new_val, self)
            return new_val

        if isinstance(expr.left, ast.MemberExpression):
            obj_val = self._eval_expr(expr.left.object, env)
            key = to_property_key(self._eval_expr(expr.left.property, env), self) if expr.left.computed else expr.left.property.name  # type: ignore[attr-defined]
            obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
            cur = obj.get(key, self)
            if op in ("&&=", "||=", "??="):
                should_assign = (
                    (op == "&&=" and to_boolean(cur))
                    or (op == "||=" and not to_boolean(cur))
                    or (op == "??=" and is_nullish(cur))
                )
                if not should_assign:
                    return cur
                new_val = self._eval_expr(expr.right, env)
            else:
                bin_op = op[:-1]
                right_val = self._eval_expr(expr.right, env)
                # Evaluate binary directly on cur and right_val
                new_val = self._eval_binary_values(bin_op, cur, right_val, expr.location)
            obj.set(key, new_val, self)
            return new_val

        raise make_js_error("ReferenceError", "Invalid left-hand side in assignment", self, expr.location)

    def _eval_binary_values(self, op: str, left: Any, right: Any, loc: Any = None) -> Any:
        dummy_env = LexicalEnvironment()
        dummy_env.bindings["__l"] = left
        dummy_env.bindings["__r"] = right
        return self._eval_binary(
            ast.BinaryExpression(operator=op, left=ast.Identifier(name="__l"), right=ast.Identifier(name="__r"), location=loc),
            dummy_env,
        )

    # --- Generator & Async Statement/Expression Evaluators ---

    def _exec_stmt_gen(self, stmt: ast.Statement, env: LexicalEnvironment) -> Generator[Any, Any, Any]:
        self._tick_execution_budget()
        if isinstance(stmt, (ast.EmptyStatement, ast.DebuggerStatement, ast.FunctionDeclaration)):
            return UNDEFINED
        if isinstance(stmt, ast.BlockStatement):
            block_env = LexicalEnvironment(parent=env, is_var_scope=False)
            self._hoist_declarations(stmt.body, block_env)
            last: Any = UNDEFINED
            for s in stmt.body:
                last = yield from self._exec_stmt_gen(s, block_env)
            return last
        if isinstance(stmt, ast.ExpressionStatement):
            return (yield from self._eval_expr_gen(stmt.expression, env))
        if isinstance(stmt, ast.VariableDeclaration):
            for decl in stmt.declarations:
                val = (yield from self._eval_expr_gen(decl.init, env)) if decl.init is not None else UNDEFINED
                self._bind_pattern(decl.id, val, env, mode="var" if stmt.kind == "var" else "init")
            return UNDEFINED
        if isinstance(stmt, ast.IfStatement):
            test = yield from self._eval_expr_gen(stmt.test, env)
            if to_boolean(test):
                return (yield from self._exec_stmt_gen(stmt.consequent, env))
            if stmt.alternate is not None:
                return (yield from self._exec_stmt_gen(stmt.alternate, env))
            return UNDEFINED
        if isinstance(stmt, ast.WhileStatement):
            while to_boolean((yield from self._eval_expr_gen(stmt.test, env))):
                try:
                    yield from self._exec_stmt_gen(stmt.body, env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                    continue
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
            return UNDEFINED
        if isinstance(stmt, ast.ForStatement):
            for_env = LexicalEnvironment(parent=env, is_var_scope=False)
            if isinstance(stmt.init, ast.VariableDeclaration):
                if stmt.init.kind in ("let", "const"):
                    for d in stmt.init.declarations:
                        for n in self._pattern_names(d.id):
                            for_env.declare_lexical_uninitialized(n, is_const=(stmt.init.kind == "const"))
                yield from self._exec_stmt_gen(stmt.init, for_env)
            elif stmt.init is not None:
                yield from self._eval_expr_gen(stmt.init, for_env)
            while True:
                if stmt.test is not None and not to_boolean((yield from self._eval_expr_gen(stmt.test, for_env))):
                    break
                try:
                    yield from self._exec_stmt_gen(stmt.body, for_env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
                if stmt.update is not None:
                    yield from self._eval_expr_gen(stmt.update, for_env)
            return UNDEFINED
        if isinstance(stmt, ast.ForOfStatement):
            right = yield from self._eval_expr_gen(stmt.right, env)

            def _bind_forof_item(item_val: Any) -> LexicalEnvironment:
                iter_env = LexicalEnvironment(parent=env, is_var_scope=False)
                if isinstance(stmt.left, ast.VariableDeclaration):
                    decl = stmt.left.declarations[0]
                    if stmt.left.kind in ("let", "const"):
                        for n in self._pattern_names(decl.id):
                            iter_env.declare_lexical_uninitialized(n, is_const=(stmt.left.kind == "const"))
                        self._bind_pattern(decl.id, item_val, iter_env, mode="init")
                    else:
                        self._bind_pattern(decl.id, item_val, iter_env, mode="var")
                else:
                    self._bind_pattern(stmt.left, item_val, iter_env, mode="assign")  # type: ignore[arg-type]
                return iter_env

            if stmt.is_await:
                async_iter_fn = right.get(SYM_ASYNC_ITERATOR, self) if isinstance(right, JSObject) else UNDEFINED
                if is_callable(async_iter_fn):
                    iterator = async_iter_fn.call(right, [], self)
                    if not isinstance(iterator, JSObject):
                        raise make_js_error("TypeError", "Async iterator must be an object", self, stmt.location)
                    closed_early = False
                    try:
                        while True:
                            next_fn = iterator.get("next", self)
                            if not is_callable(next_fn):
                                raise make_js_error("TypeError", "Async iterator has no callable next()", self, stmt.location)
                            step_promise = next_fn.call(iterator, [], self)
                            step_res = yield _AwaitMarker(step_promise)
                            if not isinstance(step_res, JSObject):
                                raise make_js_error("TypeError", "Iterator result is not an object", self, stmt.location)
                            if to_boolean(step_res.get("done", self)):
                                break
                            item = step_res.get("value", self)
                            iter_env = _bind_forof_item(item)
                            try:
                                yield from self._exec_stmt_gen(stmt.body, iter_env)
                            except ContinueSignal as c:
                                if c.label is not None:
                                    closed_early = True
                                    raise
                                continue
                            except BreakSignal as b:
                                closed_early = True
                                if b.label is not None:
                                    raise
                                break
                            except (ReturnSignal, JSErrorException):
                                closed_early = True
                                raise
                    finally:
                        if closed_early:
                            ret_fn = iterator.get("return", self)
                            if is_callable(ret_fn):
                                ret_res = ret_fn.call(iterator, [], self)
                                if isinstance(ret_res, JSPromise):
                                    yield _AwaitMarker(ret_res)
                    return UNDEFINED
                # Fallback: CreateAsyncFromSyncIterator over [Symbol.iterator]
                items = self.iterate(right)
                for raw_item in items:
                    item = yield _AwaitMarker(raw_item)
                    iter_env = _bind_forof_item(item)
                    try:
                        yield from self._exec_stmt_gen(stmt.body, iter_env)
                    except ContinueSignal as c:
                        if c.label is not None:
                            raise
                        continue
                    except BreakSignal as b:
                        if b.label is not None:
                            raise
                        break
                return UNDEFINED

            items = self.iterate(right)
            for item in items:
                iter_env = _bind_forof_item(item)
                try:
                    yield from self._exec_stmt_gen(stmt.body, iter_env)
                except ContinueSignal as c:
                    if c.label is not None:
                        raise
                    continue
                except BreakSignal as b:
                    if b.label is not None:
                        raise
                    break
            return UNDEFINED
        if isinstance(stmt, ast.ReturnStatement):
            val = (yield from self._eval_expr_gen(stmt.argument, env)) if stmt.argument is not None else UNDEFINED
            raise ReturnSignal(val)
        if isinstance(stmt, ast.ThrowStatement):
            val = yield from self._eval_expr_gen(stmt.argument, env)
            raise JSErrorException(val, location=stmt.location, stack_frames=list(reversed(self.call_stack)))
        if isinstance(stmt, ast.TryStatement):
            try:
                return (yield from self._exec_stmt_gen(stmt.block, env))
            except JSErrorException as exc:
                if stmt.handler is not None:
                    catch_env = LexicalEnvironment(parent=env, is_var_scope=False)
                    if stmt.handler.param is not None:
                        for n in self._pattern_names(stmt.handler.param):
                            catch_env.declare_lexical_uninitialized(n)
                        self._bind_pattern(stmt.handler.param, exc.js_value, catch_env, mode="init")
                    return (yield from self._exec_stmt_gen(stmt.handler.body, catch_env))
                raise
            finally:
                if stmt.finalizer is not None:
                    yield from self._exec_stmt_gen(stmt.finalizer, env)
        return self._exec_stmt(stmt, env)

    def _eval_expr_gen(self, expr: ast.Expression, env: LexicalEnvironment) -> Generator[Any, Any, Any]:
        self._tick_execution_budget()
        if isinstance(expr, ast.AwaitExpression):
            val = yield from self._eval_expr_gen(expr.argument, env)
            res = yield _AwaitMarker(val)
            return res
        if isinstance(expr, ast.YieldExpression):
            val = (yield from self._eval_expr_gen(expr.argument, env)) if expr.argument is not None else UNDEFINED
            if expr.delegate:
                if env.in_async_generator() and isinstance(val, JSObject):
                    async_iter_fn = val.get(SYM_ASYNC_ITERATOR, self)
                    if is_callable(async_iter_fn):
                        iterator = async_iter_fn.call(val, [], self)
                        sent: Any = UNDEFINED
                        started = False
                        while True:
                            next_fn = iterator.get("next", self)
                            step_res = next_fn.call(iterator, [sent] if started else [], self)
                            step_obj = yield _AwaitMarker(step_res)
                            started = True
                            if to_boolean(step_obj.get("done", self)):
                                return step_obj.get("value", self)
                            try:
                                sent_val = yield step_obj.get("value", self)
                                sent = UNDEFINED if sent_val is None else sent_val
                            except JSErrorException as exc:
                                throw_fn = iterator.get("throw", self)
                                if is_callable(throw_fn):
                                    step_res = throw_fn.call(iterator, [exc.js_value], self)
                                    step_obj = yield _AwaitMarker(step_res)
                                    if to_boolean(step_obj.get("done", self)):
                                        return step_obj.get("value", self)
                                    sent_val = yield step_obj.get("value", self)
                                    sent = UNDEFINED if sent_val is None else sent_val
                                else:
                                    raise
                if isinstance(val, JSObject):
                    iter_fn = val.get(SYM_ITERATOR, self)
                    if is_callable(iter_fn):
                        iterator = iter_fn.call(val, [], self)
                        sent: Any = UNDEFINED
                        started = False
                        while True:
                            next_fn = iterator.get("next", self)
                            step_obj = next_fn.call(iterator, [sent] if started else [], self)
                            started = True
                            if to_boolean(step_obj.get("done", self)):
                                return step_obj.get("value", self)
                            try:
                                sent_val = yield step_obj.get("value", self)
                                sent = UNDEFINED if sent_val is None else sent_val
                            except JSErrorException as exc:
                                throw_fn = iterator.get("throw", self)
                                if is_callable(throw_fn):
                                    step_obj = throw_fn.call(iterator, [exc.js_value], self)
                                    if to_boolean(step_obj.get("done", self)):
                                        return step_obj.get("value", self)
                                    sent_val = yield step_obj.get("value", self)
                                    sent = UNDEFINED if sent_val is None else sent_val
                                else:
                                    raise
                items = self.iterate(val)
                for it in items:
                    yield it
                return UNDEFINED
            res = yield val
            return UNDEFINED if res is None else res
        if isinstance(expr, ast.BinaryExpression):
            l = yield from self._eval_expr_gen(expr.left, env)
            r = yield from self._eval_expr_gen(expr.right, env)
            return self._eval_binary_values(expr.operator, l, r, expr.location)
        if isinstance(expr, ast.LogicalExpression):
            l = yield from self._eval_expr_gen(expr.left, env)
            if expr.operator == "&&":
                return (yield from self._eval_expr_gen(expr.right, env)) if to_boolean(l) else l
            if expr.operator == "||":
                return l if to_boolean(l) else (yield from self._eval_expr_gen(expr.right, env))
            return (yield from self._eval_expr_gen(expr.right, env)) if is_nullish(l) else l
        if isinstance(expr, ast.CallExpression):
            if isinstance(expr.callee, ast.MemberExpression):
                obj_val = yield from self._eval_expr_gen(expr.callee.object, env)
                key = to_property_key((yield from self._eval_expr_gen(expr.callee.property, env)), self) if expr.callee.computed else expr.callee.property.name  # type: ignore[attr-defined]
                obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
                fn = obj.get(key, self)
                receiver: Any = obj
            else:
                receiver = UNDEFINED
                fn = yield from self._eval_expr_gen(expr.callee, env)
            if not is_callable(fn):
                raise make_js_error("TypeError", f"{js_typeof(fn)} is not a function", self, expr.location)
            args = []
            for a in expr.arguments:
                if isinstance(a, ast.SpreadElement):
                    args.extend(self.iterate((yield from self._eval_expr_gen(a.argument, env))))
                else:
                    args.append((yield from self._eval_expr_gen(a, env)))
            return fn.call(receiver, args, self)
        if isinstance(expr, ast.ArrayExpression):
            elems: List[Any] = []
            for el in expr.elements:
                if el is None:
                    elems.append(UNDEFINED)
                elif isinstance(el, ast.SpreadElement):
                    elems.extend(self.iterate((yield from self._eval_expr_gen(el.argument, env))))
                else:
                    elems.append((yield from self._eval_expr_gen(el, env)))
            return JSArray(elems, prototype=self.array_prototype)
        if isinstance(expr, ast.AssignmentExpression):
            if expr.operator == "=":
                val = yield from self._eval_expr_gen(expr.right, env)
                if isinstance(expr.left, ast.Identifier):
                    env.set(expr.left.name, val, self)
                elif isinstance(expr.left, ast.MemberExpression):
                    self._assign_member(expr.left, val, env)
                else:
                    self._bind_pattern(expr.left, val, env, mode="assign")  # type: ignore[arg-type]
                return val
            return self._eval_assignment(expr, env)
        if isinstance(expr, ast.TemplateLiteral):
            parts = [expr.quasis[0]]
            for idx, sub in enumerate(expr.expressions):
                parts.append(to_string((yield from self._eval_expr_gen(sub, env)), self))
                parts.append(expr.quasis[idx + 1])
            return "".join(parts)
        if isinstance(expr, ast.ObjectExpression):
            obj = JSObject(prototype=self.object_prototype)
            self.gc.track(obj)
            for p in expr.properties:
                if isinstance(p, ast.SpreadElement):
                    src = yield from self._eval_expr_gen(p.argument, env)
                    if not is_nullish(src):
                        src_obj = src if isinstance(src, JSObject) else self.box_primitive(src)
                        for k in src_obj.own_keys(include_symbols=True, enumerable_only=True):
                            obj.define_own_property_value(k, src_obj.get(k, self))
                else:
                    if p.computed:
                        key = to_property_key((yield from self._eval_expr_gen(p.key, env)), self)
                    else:
                        key = self._eval_property_key(p.key, False, env)
                    val = yield from self._eval_expr_gen(p.value, env)
                    if p.kind in ("get", "set"):
                        existing = obj.get_own_property_descriptor(key)
                        getter = val if p.kind == "get" else (existing.getter if existing and existing.is_accessor else None)
                        setter = val if p.kind == "set" else (existing.setter if existing and existing.is_accessor else None)
                        obj.define_own_property(
                            key,
                            PropertyDescriptor(getter=getter, setter=setter, enumerable=True, configurable=True, is_accessor=True),
                            self,
                        )
                    else:
                        obj.define_own_property_value(key, val)
            return obj
        if isinstance(expr, ast.ConditionalExpression):
            test = yield from self._eval_expr_gen(expr.test, env)
            branch = expr.consequent if to_boolean(test) else expr.alternate
            return (yield from self._eval_expr_gen(branch, env))
        if isinstance(expr, ast.UnaryExpression):
            if expr.operator in ("typeof", "delete"):
                return self._eval_unary(expr, env)
            val = yield from self._eval_expr_gen(expr.argument, env)
            if expr.operator == "void":
                return UNDEFINED
            if expr.operator == "!":
                return not to_boolean(val)
            if expr.operator == "+":
                return to_number(val, self)
            if expr.operator == "-":
                return JSBigInt(-val.value) if is_bigint(val) else -to_number(val, self)
            if expr.operator == "~":
                return JSBigInt(~val.value) if is_bigint(val) else float(~to_int32(val, self))
            return UNDEFINED
        if isinstance(expr, ast.MemberExpression):
            obj_val = yield from self._eval_expr_gen(expr.object, env)
            if expr.optional and is_nullish(obj_val):
                return UNDEFINED
            if is_nullish(obj_val):
                raise make_js_error("TypeError", f"Cannot read properties of {obj_val}", self, expr.location)
            key = to_property_key((yield from self._eval_expr_gen(expr.property, env)), self) if expr.computed else expr.property.name  # type: ignore[attr-defined]
            obj = obj_val if isinstance(obj_val, JSObject) else self.box_primitive(obj_val)
            return obj.get(key, self)
        if isinstance(expr, ast.NewExpression):
            callee = yield from self._eval_expr_gen(expr.callee, env)
            if not is_callable(callee):
                raise make_js_error("TypeError", "Value is not a constructor", self, expr.location)
            args = []
            for a in expr.arguments:
                if isinstance(a, ast.SpreadElement):
                    args.extend(self.iterate((yield from self._eval_expr_gen(a.argument, env))))
                else:
                    args.append((yield from self._eval_expr_gen(a, env)))
            return callee.construct(args, self, callee)
        if isinstance(expr, ast.SequenceExpression):
            res: Any = UNDEFINED
            for sub in expr.expressions:
                res = yield from self._eval_expr_gen(sub, env)
            return res
        return self._eval_expr(expr, env)
