"""Reliability, safety, memory, and edge-case tests for PythonJS 0.4.0."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer, LexerError
from pythonjs.parser import ParseError, Parser
from pythonjs.runtime.errors import JSErrorException
from pythonjs.runtime.interpreter import Interpreter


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


if __name__ == "__main__":
    unittest.main()
