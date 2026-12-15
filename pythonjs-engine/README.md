# PythonJS — JavaScript Engine in Python (v0.4.0)

PythonJS is an independently implemented JavaScript (ECMAScript) interpreter and runtime written in Python 3.10+ without relying on Node.js, V8, or any external JavaScript engine. Its runtime dependency is used to enforce time limits on regular-expression matching.

## Features

- **Full Execution Pipeline**: `Source → Lexer → Parser → AST → Semantic Analyzer → Runtime → Execution`
- **Modern JavaScript Syntax**: `var`/`let`/`const` (with hoisting & Temporal Dead Zone), template literals, destructuring, spread/rest, arrow functions, default parameters, classes (`extends`, `super`, `static`, getters/setters, public & `#private` class fields/methods), generators (`function*`, `yield`, `yield*`), `async`/`await` (including top-level `await` in modules), `async function*` (with async `yield*` delegation) & `for await...of`, ES modules (`import`/`export`, circular imports, live bindings, dynamic `import()`), `with` (sloppy mode, respecting `Symbol.unscopables`), `eval()` & `new Function()`, `BigInt`, `Symbol`, `Proxy`, `Reflect`, and `RegExp`.
- **ECMAScript Runtime Semantics**: IEEE 754 `Number` (`NaN`, `Infinity`, `-0`), UTF-16 string code-unit semantics, `undefined` vs `null`, `ToPrimitive` / `ToNumber` / `ToString` / `ToBoolean`, strict (`===`) vs abstract (`==`) equality, property descriptors, prototype chains, closures, `this` binding, `new (fn.bind(...))`, event loop with microtask queue and timers, and `weakref`-backed garbage collection.
- **Standard Library**: `Object`, `Array`, `String`, `Number`, `Boolean`, `Math`, `JSON`, `Date`, `RegExp`, `Map`, `Set`, `WeakMap`, `WeakSet`, `ArrayBuffer`, `SharedArrayBuffer`, `DataView`, `Atomics`, `TypedArray` (`Int8Array`, `Uint8Array`, `Uint8ClampedArray`, `Int16Array`, `Uint16Array`, `Int32Array`, `Uint32Array`, `Float32Array`, `Float64Array`), basic `Intl` (`NumberFormat`, `Collator`, `DateTimeFormat`), `Promise`, `Error` hierarchy, `Symbol`, `BigInt`, `Proxy`, `Reflect`, `eval`, `Function`, `console`, `setTimeout`, `queueMicrotask`.

## Installation & Usage

Create a virtual environment and install the project and its Python dependency in editable mode:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install setuptools wheel
.venv/bin/python -m pip install -e . --no-build-isolation
```

Use the installed command to run, check, or explore JavaScript:

```bash
.venv/bin/pythonjs run examples/hello.js

# Play the deterministic lunar outpost survival simulation
.venv/bin/pythonjs run examples/last_light.js

# Lex, parse, and statically check a file
.venv/bin/pythonjs check examples/hello.js

# Start the interactive REPL
.venv/bin/pythonjs repl

# Print version
.venv/bin/pythonjs version
```

If the `regex` dependency is already installed in your active Python environment, you can invoke the repository wrapper without installing PythonJS itself:

```bash
python3 pythonjs run examples/hello.js
```

`examples/last_light.js` is a larger strategy-game example. Edit its `COMMANDS` array to experiment with different 12-day survival plans.

## Running Tests & Benchmarks

```bash
# Full test suite (unit, integration, Test262 harness, reliability, and Node.js differential tests)
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v

# Performance benchmark suite
.venv/bin/python benchmarks/bench_suite.py
```

Note: `tests/test_differential_node.py` and `tests/test_phase4_features.py` use `node` as an optional reference oracle if available on `PATH` and skip automatically if Node.js is not installed. Node.js is never a runtime dependency.

Each `Interpreter` execution is limited to 1,000,000 interpreter steps or 5 seconds by default. These limits can be adjusted with `max_execution_steps` and `max_execution_seconds` when creating an `Interpreter`. Regular-expression operations time out after 0.25 seconds, and patterns longer than 10,000 characters are rejected. These safeguards limit common CPU exhaustion cases but do not impose a memory limit or provide operating-system isolation; use a separate restricted process to run hostile JavaScript.

See `docs/architecture.md` for internal design and `docs/compatibility.md` for supported features, test coverage, and known limitations.
