"""Reliability, safety, memory, and edge-case tests for PythonJS 0.4.0."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer, LexerError
from pythonjs.parser import ParseError, Parser
from pythonjs.runtime.errors import JSErrorException
from pythonjs.runtime.interpreter import Interpreter

ROOT = Path(__file__).resolve().parents[1]


class TestReliabilityAndSafety(unittest.TestCase):
    def test_malformed_inputs_raise_structured_errors_not_host_crashes(self) -> None:
        bad_lexer_inputs = [
            "'unterminated string",
            "/* unterminated comment",
            "/unterminated_regex",
            '"bad\\xZZ"',
            '"bad\\u{110000}"',
        ]
        for src in bad_lexer_inputs:
            with self.assertRaises(LexerError, msg=f"Expected LexerError for {src!r}"):
                Lexer(src).tokenize()

        bad_parser_inputs = [
            "const = 1;",
            "function (a, b) {}",
            "if (true {",
            "class A extends {}",
            "(" * 350 + "1" + ")" * 350,
            "{" * 350,
        ]
        for src in bad_parser_inputs:
            with self.assertRaises((ParseError, LexerError), msg=f"Expected ParseError for {src[:30]!r}"):
                tokens = Lexer(src).tokenize()
                Parser(tokens).parse()

    def test_invalid_regex_raises_js_syntax_error(self) -> None:
        interp = Interpreter()
        with self.assertRaises(JSErrorException):
            interp.execute("new RegExp('[');")

    def test_repeated_module_imports_cached_and_evaluated_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "counter.js").write_text(
                "export let loads = 0; loads += 1;",
                encoding="utf-8",
            )
            (p / "a.js").write_text("import { loads } from './counter.js'; export const a = loads;", encoding="utf-8")
            (p / "b.js").write_text("import { loads } from './counter.js'; export const b = loads;", encoding="utf-8")
            main_src = """
                import { a } from './a.js';
                import { b } from './b.js';
                import { loads } from './counter.js';
                console.log(a, b, loads);
            """
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                Interpreter().execute(main_src, filename=str(p / "main.js"))
            self.assertEqual(buf.getvalue().strip(), "1 1 1")

    def test_long_running_loop_memory_reclamation(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            interp = Interpreter()
            interp.execute("""
                let last = 0;
                for (let i = 0; i < 2000; i++) {
                    const tmp = { idx: i, arr: [i, i + 1] };
                    last = tmp.arr[1];
                }
                console.log(last);
            """)
        self.assertEqual(buf.getvalue().strip(), "2000")
        interp.gc.collect()
        stats = interp.gc.stats()
        self.assertGreater(stats.tracked_objects, 2000)
        self.assertLess(stats.live_objects, 500)

    def test_execution_budget_stops_sync_generator_and_async_loops(self) -> None:
        sources = [
            "while (true) {}",
            "for (;;) {}",
            "do {} while (true);",
            "function* loop() { while (true) {} } loop().next();",
            "async function loop() { while (true) {} } loop();",
            "try { while (true) {} } catch (e) { console.log('caught'); }",
        ]
        code = f"""
import sys
sys.path.insert(0, {str(ROOT / 'src')!r})
from pythonjs.runtime.errors import ExecutionLimitExceeded
from pythonjs.runtime.interpreter import Interpreter
for source in {sources!r}:
    try:
        Interpreter(max_execution_steps=100).execute(source)
    except ExecutionLimitExceeded:
        print("stopped")
    else:
        raise AssertionError("execution budget was not enforced")
try:
    Interpreter(max_execution_steps=1000000000, max_execution_seconds=0.01).execute(
        "while (true) {{}}"
    )
except ExecutionLimitExceeded:
    print("time-limited")
else:
    raise AssertionError("execution deadline was not enforced")
"""
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=3,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), ["stopped"] * len(sources) + ["time-limited"])

    def test_execution_time_budget_returns_with_long_timer_pending(self) -> None:
        code = f"""
import sys
sys.path.insert(0, {str(ROOT / 'src')!r})
from pythonjs.runtime.interpreter import Interpreter
Interpreter(max_execution_seconds=0.05).execute(
    "setTimeout(() => console.log('too late'), 10000);"
)
print("returned")
"""
        started = time.monotonic()
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=2,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "returned")
        self.assertLess(time.monotonic() - started, 1)

    def test_deferred_timer_execution_still_has_budget(self) -> None:
        code = f"""
import sys
sys.path.insert(0, {str(ROOT / 'src')!r})
from pythonjs.runtime.errors import ExecutionLimitExceeded
from pythonjs.runtime.interpreter import Interpreter
interpreter = Interpreter(max_execution_steps=100)
interpreter.execute(
    "setTimeout(() => {{ while (true) {{}} }}, 0);",
    drain_event_loop=False,
)
try:
    interpreter.event_loop.run_until_empty(max_wait_s=0.1)
except ExecutionLimitExceeded:
    print("stopped")
else:
    raise AssertionError("deferred timer bypassed the execution budget")
"""
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=3,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "stopped")

    def test_regexp_backtracking_is_interrupted(self) -> None:
        text = "('a'.repeat(1000) + '!')"
        pattern = "new RegExp('(a+)+$')"
        sources = [
            f"{pattern}.test('a'.repeat(1000) + '!');",
            f"{text}.match({pattern});",
            f"{text}.match(new RegExp('(a+)+$', 'g'));",
            f"{text}.matchAll(new RegExp('(a+)+$', 'g'));",
            f"{text}.search({pattern});",
            f"{text}.split({pattern});",
            f"{text}.replace({pattern}, 'x');",
            f"{text}.replaceAll({pattern}, 'x');",
        ]
        code = f"""
import sys
sys.path.insert(0, {str(ROOT / 'src')!r})
from pythonjs.runtime.errors import JSErrorException
from pythonjs.runtime.interpreter import Interpreter
for source in {sources!r}:
    try:
        Interpreter().execute(source)
    except JSErrorException as exc:
        assert "timed out" in str(exc)
        print("timed out")
    else:
        raise AssertionError("catastrophic match was not interrupted")
"""
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=3,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), ["timed out"] * len(sources))


if __name__ == "__main__":
    unittest.main()
