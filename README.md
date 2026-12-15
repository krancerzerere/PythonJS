# PythonJS

<p align="center">
  <img src="PythonJS Neon Orbital Logo.png" alt="PythonJS logo" width="240">
</p>

PythonJS is a JavaScript interpreter and runtime written in Python. It reads JavaScript source code, checks and parses it, then executes it using its own runtime. It does not use Node.js, V8, or another JavaScript engine.

The project is intended for learning, experimentation, and running supported JavaScript programs with a Python-based engine. It implements a broad, actively tested subset of modern ECMAScript; it is not a claim of full ECMAScript or Test262 compatibility.

## Table of contents

- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Get started](#get-started)
- [Run JavaScript](#run-javascript)
- [Command reference](#command-reference)
- [Examples](#examples)
- [Supported features](#supported-features)
- [Compatibility and limitations](#compatibility-and-limitations)
- [Tests and benchmarks](#tests-and-benchmarks)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [License](#license)

## Highlights

- **Written in Python:** the lexer, parser, analyzer, interpreter, and JavaScript built-ins are implemented in Python.
- **Small runtime footprint:** the engine uses one Python package for regular-expression matching and does not need a separate JavaScript engine.
- **A real execution pipeline:** source code is tokenized, parsed into an abstract syntax tree, checked, and then executed.
- **Modern language features:** supports features including classes, modules, generators, promises, and `async`/`await`.
- **Useful built-ins:** includes JavaScript-style objects, arrays, strings, numbers, collections, promises, regular expressions, and typed arrays.
- **Tools for trying code:** run a file, check it without executing it, or use the interactive REPL.

## How it works

When you give PythonJS a JavaScript file, it processes the program in stages:

1. **Lexing:** turns the text into tokens such as identifiers, numbers, strings, and operators.
2. **Parsing:** organizes those tokens into a structured representation of the program.
3. **Analysis:** checks language rules and keeps track of declarations and scopes.
4. **Execution:** evaluates the program with PythonJS's JavaScript runtime and built-in objects.

This design lets the project implement JavaScript behavior itself rather than translating the source into Python or delegating execution to Node.js.

## Requirements

- Python **3.10 or newer**
- Git, if you are cloning the repository

Node.js is **not** required to run PythonJS. A Node.js installation can optionally be used as a comparison engine by some differential tests.

## Get started

The engine and its Python package are in the `pythonjs-engine/` directory. From a terminal, clone the repository and move into that directory:

```bash
git clone https://github.com/krancerzerere/PythonJS.git
cd PythonJS/pythonjs-engine
```

Create a virtual environment. This keeps the project's Python tools separate from the rest of your system:

```bash
python3 -m venv .venv
```

Install the package in editable mode. `setuptools` and `wheel` are packaging tools; pip will also install the engine's regular-expression dependency:

```bash
.venv/bin/python -m pip install setuptools wheel
.venv/bin/python -m pip install -e . --no-build-isolation
```

You can now run the included example:

```bash
.venv/bin/pythonjs run examples/hello.js
```

Expected output:

```text
Hello, PythonJS!
Squares > 5: [ 9, 16, 25 ]
```

### Windows

The commands above use the Unix-style virtual environment paths. In Windows PowerShell, use:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install setuptools wheel
.\.venv\Scripts\python.exe -m pip install -e . --no-build-isolation
.\.venv\Scripts\pythonjs.exe run examples/hello.js
```

## Run JavaScript

Create a JavaScript file inside `pythonjs-engine`, for example `hello.js`:

```javascript
const names = ["Ada", "Grace", "Linus"];

for (const name of names) {
  console.log(`Hello, ${name}!`);
}
```

Run it with the installed command:

```bash
.venv/bin/pythonjs run hello.js
```

You can also invoke the repository's Python wrapper without installing the editable package:

```bash
python3 pythonjs run examples/hello.js
```

The wrapper is a Python script, so use `python3 pythonjs` rather than `./pythonjs` in environments where the executable permission is not set.

## Command reference

The `pythonjs` command has four main subcommands:

| Command | What it does |
| --- | --- |
| `pythonjs run path/to/file.js` | Executes a JavaScript file. |
| `pythonjs check path/to/file.js` | Lexes, parses, and statically checks a file without running it. |
| `pythonjs repl` | Starts an interactive JavaScript prompt. |
| `pythonjs version` | Prints the PythonJS version. |

With the virtual environment commands shown above, for example:

```bash
.venv/bin/pythonjs check examples/hello.js
.venv/bin/pythonjs repl
.venv/bin/pythonjs version
```

To leave the REPL, use `Ctrl-D` on macOS/Linux or `Ctrl-Z` followed by Enter on Windows.

## Examples

Ready-to-run programs are in `pythonjs-engine/examples/`:

- `hello.js` — basic execution and array operations
- `closures_and_classes.js` — closures and class syntax
- `generators_iterators.js` — generators and iteration
- `async_promises.js` — promises and asynchronous functions
- `last_light.js` — a turn-based lunar outpost survival simulation; edit its `COMMANDS` array to change the strategy
- `modules/` — a small example using multiple JavaScript modules

Run an example from inside `pythonjs-engine` like this:

```bash
.venv/bin/pythonjs run examples/closures_and_classes.js
```

## Supported features

PythonJS implements many commonly used JavaScript language features, including:

- `var`, `let`, and `const`, lexical scopes, closures, and temporal dead zones
- Functions, arrow functions, default and rest parameters, and destructuring
- Classes, inheritance, getters and setters, and private class fields and methods
- Common control flow, exceptions, and `for...of` / `for...in` iteration
- Generators, promises, `async`/`await`, timers, and microtasks
- ES modules with imports, exports, dynamic imports, and live bindings
- JavaScript values and conversions, including `undefined`, `null`, `BigInt`, and `Symbol`
- Prototype-based objects, property descriptors, `Proxy`, and `Reflect`
- Built-ins such as `Array`, `String`, `Math`, `JSON`, `Date`, `Map`, `Set`, and `RegExp`
- `ArrayBuffer`, `SharedArrayBuffer`, `DataView`, `Atomics`, and common typed arrays
- Basic `Intl` support for `NumberFormat`, `Collator`, and `DateTimeFormat`

This list is an overview, not a guarantee that every edge case of each feature matches a browser or Node.js. See the [compatibility guide](pythonjs-engine/docs/compatibility.md) for detailed coverage and known differences.

## Compatibility and limitations

PythonJS targets a substantial subset of modern ECMAScript, with behavior checked by unit, integration, regression, reliability, Test262-format, and optional Node.js differential tests. It does **not** currently implement every JavaScript feature or pass the complete Test262 suite.

Some current limitations include:

- Basic `Intl`, `SharedArrayBuffer`, `DataView`, and `Atomics` support is implemented; full locale data, worker synchronization, and BigInt atomic typed arrays remain limited.
- The regular-expression backend has a per-operation time limit; some JavaScript-specific regular-expression behavior differs.
- The JavaScript call stack is capped to prevent the Python host stack from overflowing.
- Execution has step and time budgets, but there is no memory quota or operating-system sandbox. Do not use PythonJS as the only isolation boundary for hostile code.

The [compatibility guide](pythonjs-engine/docs/compatibility.md) has the current detailed feature list and limitations. The [architecture guide](pythonjs-engine/docs/architecture.md) describes the internals.

## Tests and benchmarks

Run the test suite from `pythonjs-engine`:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

Some tests use Node.js as an optional reference implementation. Those tests are skipped when Node.js is not installed; Node.js is not needed to run the engine or the rest of the test suite.

To run the performance benchmarks:

```bash
.venv/bin/python benchmarks/bench_suite.py
```

## Repository layout

```text
PythonJS/
├── README.md
├── LICENSE
├── PythonJS Neon Orbital Logo.png
└── pythonjs-engine/
    ├── README.md
    ├── pyproject.toml
    ├── pythonjs
    ├── src/pythonjs/       # Engine, runtime, CLI, and built-ins
    ├── tests/              # Unit, integration, and compatibility tests
    ├── examples/           # JavaScript programs
    ├── docs/               # Architecture and compatibility documentation
    └── benchmarks/         # Performance benchmarks
```

## Contributing

Contributions and bug reports are welcome. Before opening an issue or pull request:

1. Check the compatibility guide so the current behavior and limitations are clear.
2. Include a small JavaScript example that reproduces a bug or demonstrates a proposed feature.
3. Run the relevant tests with the command above.

For changes to language behavior, focused tests help keep existing JavaScript semantics working as the interpreter grows.

## License

PythonJS is distributed under the [MIT License](LICENSE).
