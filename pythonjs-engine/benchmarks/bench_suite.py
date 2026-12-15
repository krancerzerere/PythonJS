"""Performance benchmark suite for PythonJS 0.4.0."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer
from pythonjs.parser import Parser
from pythonjs.runtime.interpreter import Interpreter


def bench(name: str, fn, iterations: int = 1) -> float:
    t0 = time.perf_counter()
    for _ in range(iterations):
        fn()
    dt = time.perf_counter() - t0
    print(f"{name:<30} {dt*1000:8.2f} ms ({iterations} runs)")
    return dt


def run_js(code: str, filename: str = "<bench>") -> None:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        Interpreter().execute(code, filename=filename)


def main() -> None:
    sample_src = """
    function sum(n) {
        let acc = 0;
        for (let i = 0; i < n; i++) acc += i;
        return acc;
    }
    const obj = { a: 1, b: 2, c: 3 };
    """ * 20

    print("=== PythonJS 0.4.0 Benchmark Suite ===")
    bench("Lexer throughput (20x)", lambda: Lexer(sample_src).tokenize(), iterations=10)
    tokens = Lexer(sample_src).tokenize()
    bench("Parser throughput (20x)", lambda: Parser(tokens).parse(), iterations=10)
    bench("Loop (10,000 iters)", lambda: run_js("let s = 0; for (let i = 0; i < 10000; i++) s += i;"))
    bench("Function calls (5,000x)", lambda: run_js("function f(x) { return x + 1; } let s = 0; for (let i = 0; i < 5000; i++) s = f(s);"))
    bench("Object property access (5k)", lambda: run_js("const o = { x: 1, y: 2 }; let s = 0; for (let i = 0; i < 5000; i++) { o.x = i; s += o.x + o.y; }"))
    bench("Array map/filter/reduce", lambda: run_js("const a = []; for (let i = 0; i < 1000; i++) a.push(i); a.map(x => x * 2).filter(x => x % 4 === 0).reduce((p, c) => p + c, 0);"))
    bench("Recursion (fib(18))", lambda: run_js("function fib(n) { return n <= 1 ? n : fib(n - 1) + fib(n - 2); } fib(18);"))

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "dep.js").write_text("export const x = 42; export function add(a, b) { return a + b; }", encoding="utf-8")
        main_js = "import { x, add } from './dep.js'; add(x, 8);"
        bench("Module loading (50x cold)", lambda: run_js(main_js, filename=str(p / "main.js")), iterations=50)


if __name__ == "__main__":
    main()
