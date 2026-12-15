"""ES Module loader and resolver for PythonJS with live bindings and circular import support."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..analyzer import SemanticAnalyzer
from ..lexer import Lexer
from ..parser import Parser
from .builtins.promise_builtin import JSPromise
from .environment import LexicalEnvironment
from .errors import JSErrorException, make_js_error
from .objects import JSObject, PropertyDescriptor
from .values import SYM_TO_STRING_TAG, UNDEFINED


class ModuleRecord:
    """Represents a linked/evaluating/evaluated ES module with live export getters."""

    def __init__(self, path: str, env: LexicalEnvironment) -> None:
        self.path = path
        self.env = env
        self.getters: Dict[str, Callable[[], Any]] = {}
        self.exports_cache: Dict[str, Any] = {}
        self.evaluated = False


class JSModuleNamespace(JSObject):
    """Live module namespace object returned by `import * as ns` and dynamic `import()`."""

    def __init__(self, exports_or_getters: Dict[str, Any], prototype: Optional[JSObject] = None) -> None:
        super().__init__(prototype=prototype)
        self.define_own_property_value(SYM_TO_STRING_TAG, "Module", writable=False, enumerable=False, configurable=False)
        self._getters: Dict[str, Callable[[], Any]] = {}
        for k, v in exports_or_getters.items():
            if callable(v) and not isinstance(v, JSObject):
                self._getters[k] = v
            else:
                self._getters[k] = (lambda val=v: val)
        self.extensible = False

    def has_own_property(self, key: Any) -> bool:
        if isinstance(key, str) and key in self._getters:
            return True
        return super().has_own_property(key)

    def get_own_property_descriptor(self, key: Any) -> Optional[PropertyDescriptor]:
        if isinstance(key, str) and key in self._getters:
            return PropertyDescriptor(
                value=self._getters[key](),
                writable=False,
                enumerable=True,
                configurable=False,
            )
        return super().get_own_property_descriptor(key)

    def get(self, key: Any, interpreter: Optional[Any] = None, receiver: Optional[Any] = None) -> Any:
        if isinstance(key, str) and key in self._getters:
            return self._getters[key]()
        return super().get(key, interpreter, receiver)

    def set(self, key: Any, value: Any, interpreter: Optional[Any] = None, strict: bool = False) -> bool:
        raise make_js_error("TypeError", f"Cannot assign to read only property '{key}' of module", interpreter)

    def own_keys(self, include_symbols: bool = True, enumerable_only: bool = False) -> List[Any]:
        keys: List[Any] = sorted(self._getters.keys())
        for k in super().own_keys(include_symbols=include_symbols, enumerable_only=enumerable_only):
            if k not in self._getters:
                keys.append(k)
        return keys


class ModuleLoader:
    """Loads, parses, links, and caches ES modules from the filesystem."""

    def __init__(self, interpreter: Any) -> None:
        self.interpreter = interpreter
        self.cache: Dict[str, ModuleRecord] = {}

    def resolve_path(self, specifier: str, referrer: Optional[str] = None) -> Path:
        base_dir = Path(referrer).resolve().parent if referrer and referrer not in ("<input>", "<repl>") else Path.cwd()
        candidate = (base_dir / specifier).resolve()
        if candidate.is_file():
            return candidate
        for ext in (".js", ".mjs"):
            with_ext = Path(str(candidate) + ext)
            if with_ext.is_file():
                return with_ext
        if candidate.is_dir():
            for idx in ("index.js", "index.mjs"):
                idx_file = candidate / idx
                if idx_file.is_file():
                    return idx_file
        raise make_js_error("Error", f"Cannot find module '{specifier}'", self.interpreter)

    def load_module(self, specifier: str, referrer: Optional[str] = None) -> ModuleRecord:
        path = self.resolve_path(specifier, referrer)
        key = str(path)
        if key in self.cache:
            return self.cache[key]

        source = path.read_text(encoding="utf-8")
        tokens = Lexer(source, filename=key).tokenize()
        program = Parser(tokens, source_type="module").parse()
        SemanticAnalyzer().analyze(program)

        mod_env = LexicalEnvironment(
            parent=self.interpreter.global_env,
            is_var_scope=True,
            this_binding=UNDEFINED,
        )
        record = ModuleRecord(path=key, env=mod_env)
        # Cache BEFORE executing to support circular imports!
        self.cache[key] = record

        self.interpreter.execute_module_program(
            program,
            mod_env,
            record.exports_cache,
            module_path=key,
            module_record=record,
        )
        record.evaluated = True
        return record

    def dynamic_import(self, specifier: str, referrer: Optional[str] = None) -> JSPromise:
        promise = JSPromise(self.interpreter)
        try:
            record = self.load_module(specifier, referrer)
            ns = JSModuleNamespace(record.getters, prototype=None)
            promise.resolve(ns)
        except JSErrorException as exc:
            promise.reject(exc.js_value)
        except Exception as exc:
            promise.reject(make_js_error("Error", str(exc), self.interpreter).js_value)
        return promise
