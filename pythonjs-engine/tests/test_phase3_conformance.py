"""Phase 3 Test262-style conformance and regression tests for PythonJS 0.3.0."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime.interpreter import Interpreter


def run_and_capture(source: str, filename: str = "<input>") -> list[str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        Interpreter().execute(source, filename=filename)
    return buf.getvalue().splitlines()


class TestPhase3UTF16AndRegExp(unittest.TestCase):
    def test_utf16_surrogate_length_indexing_and_codepoints(self) -> None:
        out = run_and_capture("""
            const s = "😀a";
            console.log(s.length, s.charCodeAt(0), s.charCodeAt(1), s.codePointAt(0), s[2]);
            console.log(s.slice(2), s.substring(2, 3), s.indexOf("a"), [...s].length);
            try {
                String.fromCodePoint(-1);
            } catch (e) {
                console.log(e.name);
            }
            console.log([... "a1b2".matchAll(/(?<c>[a-z])(?<d>\\d)/g)].map(m => m.groups.c + m.groups.d).join(","));
        """)
        self.assertEqual(out, [
            "3 55357 56832 128512 a",
            "a a 2 2",
            "RangeError",
            "a1,b2",
        ])


class TestPhase3PrivateClassMembers(unittest.TestCase):
    def test_private_fields_methods_brand_isolation_and_in(self) -> None:
        out = run_and_capture("""
            class Base {
                #x = 10;
                getBaseX() { return this.#x; }
                static hasX(o) { return #x in o; }
            }
            class Derived extends Base {
                #x = 20;
                #inc() { return ++this.#x; }
                getDerivedX() { return this.#inc(); }
            }
            const d = new Derived();
            console.log(d.getBaseX(), d.getDerivedX(), Base.hasX(d), Base.hasX({}));
            try { d.#x; } catch (e) { console.log(e.name); }
        """)
        self.assertEqual(out, ["10 21 true false", "TypeError"])


class TestPhase3TopLevelAwaitAndGenerators(unittest.TestCase):
    def test_top_level_await_in_imported_module(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "dep.mjs").write_text(
                """
                const fetched = await Promise.resolve(99);
                export const value = fetched + 1;
                """,
                encoding="utf-8",
            )
            main_src = """
                import { value } from './dep.mjs';
                const extra = await Promise.resolve(5);
                console.log(value + extra);
            """
            out = run_and_capture(main_src, filename=str(p / "main.mjs"))
            self.assertEqual(out, ["105"])

    def test_yield_star_return_value_and_throw_forwarding(self) -> None:
        out = run_and_capture("""
            function* inner() {
                try {
                    yield "a";
                } catch (e) {
                    yield "caught:" + e;
                }
                return "inner-ret";
            }
            function* outer() {
                const res = yield* inner();
                yield res;
            }
            const g = outer();
            console.log(g.next().value);
            console.log(g.throw("boom").value);
            console.log(g.next().value);
        """)
        self.assertEqual(out, ["a", "caught:boom", "inner-ret"])


class TestPhase3DescriptorsAndSymbols(unittest.TestCase):
    def test_descriptors_cycle_check_and_symbol_has_instance_primitive(self) -> None:
        out = run_and_capture("""
            const a = {};
            const b = Object.create(a);
            try { Object.setPrototypeOf(a, b); } catch (e) { console.log(e.name); }

            const target = {};
            Object.defineProperties(target, {
                k: { value: 7, enumerable: true, configurable: true, writable: false }
            });
            const descs = Object.getOwnPropertyDescriptors(target);
            console.log(descs.k.value, descs.k.writable, target.propertyIsEnumerable("k"));

            class Even {
                static [Symbol.hasInstance](v) { return typeof v === "number" && v % 2 === 0; }
            }
            console.log(4 instanceof Even, 3 instanceof Even);
        """)
        self.assertEqual(out, ["TypeError", "7 false true", "true false"])


if __name__ == "__main__":
    unittest.main()
