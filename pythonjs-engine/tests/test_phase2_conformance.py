"""Phase 2 & Test262-style conformance tests for ES Modules, Async Iteration, RegExp, and Unicode."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer, LexerError
from pythonjs.runtime.errors import JSErrorException
from pythonjs.runtime.interpreter import Interpreter


def run_and_capture(source: str, filename: str = "<input>") -> list[str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        Interpreter().execute(source, filename=filename)
    return buf.getvalue().splitlines()


class TestPhase2Modules(unittest.TestCase):
    def test_live_bindings_namespace_and_readonly_imports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "counter.mjs").write_text(
                """
                export let count = 0;
                export function inc() { count += 1; }
                """,
                encoding="utf-8",
            )
            (p / "reexport.mjs").write_text(
                """
                export { count as total, inc } from './counter.mjs';
                export * from './counter.mjs';
                """,
                encoding="utf-8",
            )
            main_file = p / "main.mjs"
            main_src = """
                import { total, inc } from './reexport.mjs';
                import * as ns from './counter.mjs';
                console.log(total, ns.count);
                inc();
                console.log(total, ns.count);
                try {
                    total = 99;
                } catch (e) {
                    console.log(e.name);
                }
                try {
                    ns.count = 99;
                } catch (e) {
                    console.log(e.name);
                }
            """
            out = run_and_capture(main_src, filename=str(main_file))
            self.assertEqual(out, ["0 0", "1 1", "TypeError", "TypeError"])

    def test_circular_module_imports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "a.js").write_text(
                """
                import { bVal, incB } from './b.js';
                export let aVal = 10;
                export function getA() { return aVal; }
                console.log("a1", bVal);
                incB();
                console.log("a2", bVal);
                """,
                encoding="utf-8",
            )
            (p / "b.js").write_text(
                """
                import { getA } from './a.js';
                export let bVal = 1;
                export function incB() { bVal += 1; }
                console.log("b", typeof getA);
                """,
                encoding="utf-8",
            )
            out = run_and_capture((p / "a.js").read_text(encoding="utf-8"), filename=str(p / "a.js"))
            self.assertEqual(out, ["b function", "a1 1", "a2 2"])


class TestPhase2AsyncIteration(unittest.TestCase):
    def test_async_generator_and_for_await_early_break(self) -> None:
        out = run_and_capture("""
            let closed = false;
            const custom = {
                [Symbol.asyncIterator]() {
                    let i = 0;
                    return {
                        async next() {
                            return { value: ++i, done: false };
                        },
                        async return() {
                            closed = true;
                            return { value: undefined, done: true };
                        }
                    };
                }
            };
            async function* asyncGen() {
                yield await Promise.resolve("x");
                yield "y";
            }
            async function run() {
                const a = [];
                for await (const v of asyncGen()) a.push(v);
                const b = [];
                for await (const v of custom) {
                    b.push(v);
                    if (v === 2) break;
                }
                const c = [];
                for await (const v of [Promise.resolve(7), 8]) c.push(v);
                console.log(a.join(","), b.join(","), closed, c.join(","));
            }
            run();
        """)
        self.assertEqual(out, ["x,y 1,2 true 7,8"])


class TestPhase2RegExpAndUnicode(unittest.TestCase):
    def test_named_groups_backrefs_and_replacements(self) -> None:
        out = run_and_capture("""
            const re = /(?<word>\\w+)-\\k<word>/;
            const m = re.exec("hi-hi");
            console.log(m.groups.word, Object.getPrototypeOf(m.groups) === null);
            console.log("2026-12-15".replace(/(?<y>\\d{4})-(?<m>\\d{2})-(?<d>\\d{2})/, "$<d>/$<m>/$<y>"));
            console.log("abab".replaceAll("a", "$&!"));
        """)
        self.assertEqual(out, ["hi true", "15/12/2026", "a!ba!b"])

    def test_unicode_identifiers_surrogates_and_escaped_keywords(self) -> None:
        out = run_and_capture("""
            const αβγ = 10;
            const \\u03B4 = 5;
            console.log(αβγ + δ, "\\uD83D\\uDE00" === "\\u{1F600}", "\\u{1F600}" === "😀");
        """)
        self.assertEqual(out, ["15 true true"])

        with self.assertRaises(LexerError):
            Lexer("const \\u0069f = 1;").tokenize()


if __name__ == "__main__":
    unittest.main()
