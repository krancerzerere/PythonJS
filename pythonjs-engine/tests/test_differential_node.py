"""Differential tests comparing PythonJS output against Node.js as a reference oracle.

Node.js is used strictly in the test suite for differential verification and is
never imported or invoked by the PythonJS interpreter/runtime.
"""

import contextlib
import io
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime.interpreter import Interpreter

NODE_BIN = shutil.which("node")


def run_pythonjs(source: str) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        Interpreter().execute(source)
    return buf.getvalue().strip()


def run_node(source: str) -> str:
    proc = subprocess.run(
        [NODE_BIN, "--input-type=module", "-e", source],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Node failed: {proc.stderr}")
    return proc.stdout.strip()


DIFFERENTIAL_CASES = {
    "coercion_and_equality": """
        console.log([] == ![], [] == 0, "" == 0, null == undefined, null === undefined);
        console.log(NaN == NaN, NaN === NaN, Object.is(NaN, NaN));
        console.log(+0 === -0, Object.is(+0, -0), 1 / -0);
        console.log([] + [], [] + {}, {} + []);
    """,
    "closures_tdz_and_loops": """
        const fns = [];
        for (let i = 0; i < 3; i++) fns.push(() => i);
        console.log(fns.map(f => f()).join(","));
        {
            let x = 1;
            {
                let x = 2;
                console.log(x);
            }
            console.log(x);
        }
        try {
            console.log(tdzVar);
            let tdzVar = 5;
        } catch (e) {
            console.log(e.name);
        }
    """,
    "classes_and_prototypes": """
        class A {
            baseField = 10;
            constructor(v) { this.v = v; }
            speak() { return "A:" + this.v; }
        }
        class B extends A {
            childField = this.baseField + 5;
            constructor(v) { super(v * 2); }
            speak() { return super.speak() + "/B:" + this.childField; }
        }
        const b = new B(3);
        console.log(b.speak(), b instanceof A, b instanceof B);
    """,
    "regexp_named_groups_and_replace": """
        const re = /(?<y>\\d{4})-(?<m>\\d{2})-(?<d>\\d{2})/;
        const m = re.exec("2026-12-15");
        console.log(m.groups.y, m.groups.m, m.groups.d, Object.getPrototypeOf(m.groups) === null);
        console.log("2026-12-15".replace(re, "$<d>.$<m>.$<y>"));
        console.log("hello world".replace(/(\\w+) (\\w+)/, "$2-$1"));
        console.log("abc".replace("b", "[$&-$$-$`-$']"));
        console.log(/(?<w>\\w+)-\\k<w>/.test("ok-ok"), /(?<w>\\w+)-\\k<w>/.test("ok-no"));
    """,
    "unicode_identifiers_and_escapes": """
        const \\u0061bc = 11;
        const αβ = 22;
        const \\u{64}ef = 33;
        console.log(abc, αβ, def);
        console.log("\\uD83D\\uDE00" === "\\u{1F600}", `a\r\nb\rc`.split("\\n").length);
    """,
    "async_promises_and_async_iter": """
        async function* gen() {
            yield await Promise.resolve(1);
            yield await Promise.resolve(2);
            yield 3;
        }
        async function main() {
            const items = [];
            for await (const x of gen()) items.push(x);
            const pAll = await Promise.all([Promise.resolve(4), Promise.resolve(5)]);
            console.log(items.join(","), pAll.join(","));
        }
        main();
    """,
    "try_catch_finally_and_errors": """
        function testFinally() {
            try {
                return 1;
            } finally {
                // should still run
            }
        }
        function testOverride() {
            try {
                return 1;
            } finally {
                return 2;
            }
        }
        console.log(testFinally(), testOverride());
        function inf() { return inf(); }
        try { inf(); } catch (e) { console.log(e.name); }
    """,
    "array_map_set_json": """
        const arr = [1, 2, 3, 4, 5];
        console.log(arr.reduce((a, b) => a + b, 0), arr.slice(-2).join(","));
        const m = new Map([["a", 1], ["b", 2]]);
        console.log(m.get("a"), m.has("b"), m.size);
        const s = new Set([1, 2, 2, 3]);
        console.log([...s].join(","), s.size);
        console.log(JSON.stringify({ x: 1, y: [true, null, "hi"] }));
    """,
    "utf16_strings_and_surrogates": """
        const s = "😀a";
        console.log(s.length, s.charCodeAt(0), s.charCodeAt(1), s.codePointAt(0), s[2]);
        console.log(s.slice(2), s.indexOf("a"), String.fromCharCode(0xD83D, 0xDE00) === "😀");
        console.log(String.fromCodePoint(0x1F600) === "😀", [...s].length);
    """,
    "private_class_fields_and_methods": """
        class Secret {
            static #count = 0;
            #val;
            constructor(v) {
                this.#val = v;
                Secret.#count++;
            }
            #double() { return this.#val * 2; }
            get #secret() { return this.#double(); }
            read() { return this.#secret; }
            static hasSecret(o) { return #val in o; }
            static getCount() { return Secret.#count; }
        }
        const s = new Secret(21);
        console.log(s.read(), Secret.hasSecret(s), Secret.hasSecret({}), Secret.getCount());
    """,
    "property_descriptors_and_prototypes": """
        const proto = { inherited: 1 };
        const obj = Object.create(proto, {
            x: { value: 10, writable: false, enumerable: true, configurable: true },
            y: { get() { return this.x + 5; }, enumerable: true, configurable: true },
        });
        console.log(obj.inherited, obj.x, obj.y, obj.propertyIsEnumerable("x"));
        const descs = Object.getOwnPropertyDescriptors(obj);
        console.log(descs.x.writable, typeof descs.y.get);
        Object.freeze(obj);
        console.log(Object.isFrozen(obj), Object.isExtensible(obj));
        try { Object.setPrototypeOf(obj, {}); } catch (e) { console.log(e.name); }
    """,
    "top_level_await_and_yield_star": """
        const v = await Promise.resolve(42);
        function* sub() {
            yield 1;
            yield 2;
            return "done-val";
        }
        function* mainGen() {
            const r = yield* sub();
            yield r;
        }
        console.log(v, [...mainGen()].join(","));
    """,
    "symbols_and_well_known_symbols": """
        const custom = {
            [Symbol.toPrimitive](hint) {
                return hint === "number" ? 99 : "custom";
            },
            [Symbol.toStringTag]: "CustomTag",
        };
        console.log(+custom, `${custom}`, Object.prototype.toString.call(custom));
        class EvenChecker {
            static [Symbol.hasInstance](x) {
                return typeof x === "number" && x % 2 === 0;
            }
        }
        console.log(4 instanceof EvenChecker, 5 instanceof EvenChecker);
        const s1 = Symbol.for("shared");
        console.log(s1 === Symbol.for("shared"), Symbol.keyFor(s1));
    """,
    "try_finally_override_and_throw": """
        function f1() { try { return 1; } finally { return 2; } }
        function f2() { try { throw "a"; } finally { return "b"; } }
        function f3() { try { throw "a"; } finally { throw "b"; } }
        console.log(f1(), f2());
        try { f3(); } catch (e) { console.log(e); }
    """,
    "array_sparse_proxy_and_sort": """
        const a = [1, 2];
        a[5] = 9;
        console.log(a.length, a[3] === undefined);
        a.length = 2;
        console.log(a.length, JSON.stringify(a));
        console.log(JSON.stringify([10, 2, 1].sort()));
        console.log(Array.isArray(new Proxy([1, 2], {})), Array.from("😀a").length);
    """,
    "object_key_order_and_samevaluezero": """
        const o = { b: 1, "2": 2, a: 3, "0": 4, "10": 5 };
        console.log(Object.keys(o).join(","));
        const m = new Map();
        m.set(NaN, "nan");
        m.set(-0, "zero");
        console.log(m.get(NaN), m.get(+0), m.size);
        const s = new Set([NaN, NaN, +0, -0]);
        console.log(s.size, s.has(NaN), s.has(-0));
    """,
    "bind_new_and_strict_delete": """
        function Point(x, y) { this.x = x; this.y = y; }
        const Bound = Point.bind({ x: 99 }, 10);
        const p = new Bound(20);
        console.log(p.x, p.y, p instanceof Point);
        const o = {};
        Object.defineProperty(o, "k", { value: 1, configurable: false });
        try { delete o.k; } catch (e) { console.log(e.name); }
    """,
    "promise_combinators_and_ordering": """
        async function main() {
            const a = await Promise.all([]);
            const s = await Promise.allSettled([Promise.resolve(1), Promise.reject("err")]);
            console.log(a.length, s[0].status, s[1].status, s[1].reason);
            try {
                await Promise.any([Promise.reject(1), Promise.reject(2)]);
            } catch (e) {
                console.log(e.name);
            }
        }
        main();
    """,
    "coercion_relational_and_destructuring": """
        console.log(Number(""), Number("   "), Number(null), Number(undefined));
        console.log(null >= 0, null > 0, null == 0, undefined >= 0);
        console.log([1] == 1, [1, 2] == "1,2");
        const { a = 10, b: c = 20 } = { a: undefined, b: 5 };
        const [x, , y = 99] = [1, 2];
        console.log(a, c, x, y);
    """,
}


@unittest.skipIf(NODE_BIN is None, "Node.js reference binary not installed")
class TestDifferentialAgainstNode(unittest.TestCase):
    pass


def _make_test(name: str, src: str):
    def test_fn(self: unittest.TestCase) -> None:
        py_out = run_pythonjs(src)
        node_out = run_node(src)
        self.assertEqual(py_out, node_out, f"Mismatch for differential case '{name}'")
    return test_fn


for _case_name, _case_src in DIFFERENTIAL_CASES.items():
    setattr(TestDifferentialAgainstNode, f"test_diff_{_case_name}", _make_test(_case_name, _case_src))


if __name__ == "__main__":
    unittest.main()
