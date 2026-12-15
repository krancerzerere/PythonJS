# PythonJS Architecture (v0.4.0)

PythonJS implements a multi-stage JavaScript execution pipeline in pure Python:

1. **Lexer (`src/pythonjs/lexer/`)**
   - Tokenizes identifiers (`unicodedata`-backed `ID_Start`/`ID_Continue`), keywords, contextual keywords, IEEE 754 numbers, `BigInt` (`123n`), numeric separators (`1_000`), strings with Unicode/hex escapes and UTF-16 surrogate pair combining, template literals (`` `a ${expr} b` `` with nested braces), regex literals (`/pat/flags`), and comments while tracking `SourceLocation` and newline-precedence for Automatic Semicolon Insertion (ASI).
2. **Parser & AST (`src/pythonjs/parser/`)**
   - Recursive-descent + precedence-climbing parser producing typed AST dataclasses (`Program`, `Statement`, `WithStatement`, `Expression`, `Pattern`, `ClassBody`, `ImportDeclaration`, `ExportNamedDeclaration`, etc.).
   - Handles arrow-function lookahead vs parenthesized expressions, private `#member` syntax, and destructuring assignment conversion with bounded nesting guards (`ParseError` on excessive depth).
3. **Semantic Analyzer & Scope Manager (`src/pythonjs/analyzer/`)**
   - Builds a static `Scope` tree (`GLOBAL`, `MODULE`, `FUNCTION`, `BLOCK`, `CATCH`, `CLASS`), tracks `var` hoisting vs lexical `let`/`const`/`class` bindings, resolves identifier references, and reports early `SyntaxError`s (duplicate lexical declarations, `const` without initializer, illegal `return`/`break`/`continue`, unknown labels, escaped reserved keywords).
4. **Runtime & Execution Engine (`src/pythonjs/runtime/`)**
   - **Value System (`values.py`)**: `UNDEFINED`, `NULL`, `bool`, IEEE 754 `float`, `str` (with UTF-16 code-unit helpers), `JSBigInt`, `JSSymbol`, `JSObject`, `PropertyDescriptor`.
   - **Type Conversions (`conversions.py`)**: `ToPrimitive`, `ToBoolean`, `ToNumber`, `ToInt32`, `ToUint32`, `ToString`, `ToPropertyKey`, `SameValue`, `SameValueZero`, `===`, and `==`.
   - **Lexical Environments (`environment.py`)**: Runtime scope chain with `var` hoisting, Temporal Dead Zone (`ReferenceError`), `const` immutability (`TypeError`), `with_object` lookup (respecting `Symbol.unscopables`), `this` binding, and `super` home-object metadata.
   - **Objects & Proxies (`objects.py`)**: Prototype chain lookup, property descriptors (data & accessor `get`/`set`), `JSArray` length invariants, and `JSProxy` trap delegation.
   - **Functions & Generators (`functions.py`)**: `JSFunction`, `JSNativeFunction`, `JSBoundFunction` (including `newTarget` propagation on `construct`), `JSGenerator`, `JSAsyncGenerator` (with async `yield*` delegation), `new` construction, `arguments`, default/rest parameters, and `#private` brand storage.
   - **Interpreter (`interpreter.py`)**: Tree-walking AST evaluator with script vs strict/module mode tracking (`_strict_mode`), direct & indirect `eval()` (`eval_script`), catchable `RangeError` call-stack guard (120 frames), and a zero-allocation fast path for primitive string `.length`, UTF-16 indexing, and prototype method lookups.
   - **Event Loop (`event_loop.py`)**: FIFO microtask queue drained after synchronous execution and after each timer macrotask.
   - **Garbage Collection (`gc.py`)**: Integrates Python's cyclic generational GC with `weakref.WeakSet` object tracking and `WeakKeyDictionary`/`WeakSet` backing for JS `WeakMap`/`WeakSet`.
   - **Module Loader (`modules.py`)**: Resolves, parses, caches, and executes ES modules (`import`/`export`, `export *`, live bindings, circular imports, top-level `await`, dynamic `import()`).
   - **Standard Library (`builtins/`)**: Pure Python implementations of `Object`, `Array`, `String`, `Number`, `Boolean`, `Math`, `JSON`, `Date`, `RegExp`, `Map`, `Set`, `WeakMap`, `WeakSet`, `ArrayBuffer`, `TypedArray` (`Int8Array`–`Float64Array`, `Uint8ClampedArray`), `Promise`, `Error` hierarchy, `Symbol`, `BigInt`, `Proxy`, `Reflect`, `eval`, `Function`, `console`, timers, and URI helpers.
5. **Testing & Benchmarking (`tests/`, `benchmarks/`)**
   - Unit, integration, regression, reliability, Test262-format conformance harness (`tests/test_test262_harness.py`), optional Node.js differential suite (`tests/test_differential_node.py`, `tests/test_phase4_features.py`), and throughput benchmarks (`benchmarks/bench_suite.py`).
