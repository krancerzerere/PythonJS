import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer
from pythonjs.parser import ParseError, Parser
from pythonjs.runtime.interpreter import Interpreter


def run_and_capture(source: str) -> list[str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        Interpreter().execute(source)
    return buf.getvalue().splitlines()


class TestAuditRegressions(unittest.TestCase):
    def test_unicode_escape_identifier_and_template_crlf(self) -> None:
        out = run_and_capture(
            "const \\u0061bc = 10;\n"
            "const \\u{64}ef = 20;\n"
            "const tpl = `line1\r\nline2\rline3`;\n"
            "console.log(abc, def, tpl.split('\\n').length);"
        )
        self.assertEqual(out, ["10 20 3"])

    def test_deep_nesting_raises_parse_error_not_recursion_error(self) -> None:
        deep = "(" * 400 + "1" + ")" * 400
        with self.assertRaises(ParseError):
            Parser(Lexer(deep).tokenize()).parse()

    def test_string_replace_regex_substitution_patterns(self) -> None:
        out = run_and_capture("""
            console.log("hello world".replace(/(\\w+) (\\w+)/, "$2-$1"));
            console.log("abc".replace(/b/, "[$&-$$-$`-$']"));
            console.log("a1 b2".replaceAll(/([a-z])(\\d)/g, "$2$1"));
        """)
        self.assertEqual(out, ["world-hello", "a[b-$-a-c]c", "1a 2b"])

    def test_derived_class_fields_initialized_after_super(self) -> None:
        out = run_and_capture("""
            class Base {
                constructor() {
                    this.fromBase = "base";
                }
            }
            class Derived extends Base {
                x = 42;
                y = this.fromBase + "-ok";
                constructor() {
                    super();
                }
            }
            const d = new Derived();
            console.log(d.x, d.y);
        """)
        self.assertEqual(out, ["42 base-ok"])

    def test_await_inside_complex_expressions(self) -> None:
        out = run_and_capture("""
            async function f() {
                const obj = { a: await Promise.resolve(7) };
                const cond = (await Promise.resolve(true)) ? await Promise.resolve(2) : 0;
                const neg = !(await Promise.resolve(false));
                const mem = (await Promise.resolve({ v: 9 })).v;
                function Box(v) { this.v = v; }
                const boxed = new Box(await Promise.resolve(5));
                const seq = (await Promise.resolve(1), await Promise.resolve(3));
                console.log(obj.a, cond, neg, mem, boxed.v, seq);
            }
            f();
        """)
        self.assertEqual(out, ["7 2 true 9 5 3"])

    def test_stack_overflow_raises_catchable_range_error(self) -> None:
        out = run_and_capture("""
            function inf() { return inf(); }
            try {
                inf();
            } catch (e) {
                console.log(e.name, e instanceof RangeError);
            }
            function Ctor() { return new Ctor(); }
            try {
                new Ctor();
            } catch (e) {
                console.log(e.name, e instanceof RangeError);
            }
        """)
        self.assertEqual(out, ["RangeError true", "RangeError true"])

    def test_coercion_and_signed_zero_edge_cases(self) -> None:
        out = run_and_capture("""
            console.log([] == ![]);
            console.log([] + []);
            console.log(1 / -0);
            console.log(Object.is(+0, -0), Object.is(-0, -0));
        """)
        self.assertEqual(out, ["true", "", "-Infinity", "false true"])


if __name__ == "__main__":
    unittest.main()
