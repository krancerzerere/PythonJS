# PythonJS

<p align="center">
  <img src="PythonJS Neon Orbital Logo.png" alt="PythonJS logo" width="240">
</p>

PythonJS is a JavaScript interpreter and runtime implemented entirely in Python 3.10+, with no JavaScript engine or runtime dependencies.

## Features

- JavaScript lexer, parser, AST, semantic analyzer, and interpreter
- `var`, `let`, `const`, closures, classes, modules, generators, and `async`/`await`
- JavaScript values and ECMAScript-style conversions, prototype chains, and property descriptors
- Standard library support including `Object`, `Array`, `Promise`, `Map`, `Set`, `JSON`, `Date`, `Proxy`, and typed arrays
- Interactive REPL plus commands for running and checking JavaScript files

## Repository layout

- `pythonjs-engine/` - the Python package, CLI, tests, documentation, benchmarks, and examples
- `PythonJS Neon Orbital Logo.png` - project logo
- `LICENSE` - MIT license

## Quick start

The package requires Python 3.10 or newer.

```bash
cd pythonjs-engine

python3 -m venv .venv
.venv/bin/python -m pip install setuptools wheel
.venv/bin/python -m pip install -e . --no-build-isolation
```

Run a JavaScript example:

```bash
.venv/bin/pythonjs run examples/hello.js
```

Other commands:

```bash
.venv/bin/pythonjs check examples/hello.js
.venv/bin/pythonjs repl
.venv/bin/pythonjs version
```

You can also use the repository script:

```bash
./pythonjs run examples/hello.js
```

## Tests and benchmarks

```bash
cd pythonjs-engine
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python benchmarks/bench_suite.py
```

Node.js differential tests are optional and skip when Node.js is unavailable. PythonJS itself does not require Node.js or V8.

## Documentation

- [Engine README](pythonjs-engine/README.md)
- [Architecture](pythonjs-engine/docs/architecture.md)
- [Compatibility](pythonjs-engine/docs/compatibility.md)

## License

PythonJS is available under the [MIT License](LICENSE).
