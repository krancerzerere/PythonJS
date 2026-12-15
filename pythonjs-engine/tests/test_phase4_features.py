"""Tests for newly added features: with, eval/Function, async yield*, ArrayBuffer/TypedArray."""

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


class TestPhase4Additions(unittest.TestCase):
    def _run_js(self, code: str, source_type: str = "module") -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            Interpreter().execute(code, source_type=source_type)
        return buf.getvalue()

    def test_with_statement_sloppy_and_strict(self) -> None:
        out = self._run_js(
            """
            const o = { x: 10, y: 20 };
            o[Symbol.unscopables] = { y: true };
            var y = 100;
            with (o) {
                var z = x + y;
                x = 42;
            }
            console.log(o.x, z);
            """,
            source_type="script",
        )
        self.assertEqual(out.strip(), "42 110")

        # In strict/module mode, with is a SyntaxError
        with self.assertRaises(Exception):
            self._run_js("with ({}) {}", source_type="module")

    def test_eval_direct_indirect_and_function_ctor(self) -> None:
        out = self._run_js(
            """
            var g = 1;
            function testLocal() {
                let local = 10;
                const r1 = eval("local + 5");
                const indirect = eval;
                const r2 = indirect("g + 2");
                const fn = new Function("a", "b", "return a * b + g;");
                return [r1, r2, fn(3, 4), eval(123)].join(",");
            }
            console.log(testLocal());
            try {
                eval("const = ;");
            } catch (e) {
                console.log(e.name);
            }
            """,
            source_type="script",
        )
        self.assertEqual(out.strip().splitlines(), ["15,3,13,123", "SyntaxError"])

    def test_async_generator_yield_star_async_delegation(self) -> None:
        out = self._run_js(
            """
            async function* inner() {
                yield await Promise.resolve(1);
                yield await Promise.resolve(2);
                return 99;
            }
            async function* outer() {
                const ret = yield* inner();
                yield ret;
            }
            (async () => {
                const vals = [];
                for await (const v of outer()) vals.push(v);
                console.log(vals.join(","));
            })();
            """
        )
        self.assertEqual(out.strip(), "1,2,99")

    def test_arraybuffer_and_typedarrays(self) -> None:
        out = self._run_js(
            """
            const buf = new ArrayBuffer(8);
            const u8 = new Uint8Array(buf);
            u8[0] = 0x78;
            u8[1] = 0x56;
            u8[2] = 0x34;
            u8[3] = 0x12;
            const i32 = new Int32Array(buf);
            const clamped = new Uint8ClampedArray([-5, 12.6, 300]);
            const f64 = new Float64Array([1.5, 2.5]);
            console.log(i32[0].toString(16));
            console.log(clamped.join(","));
            console.log(f64.map(x => x * 2).join(","));
            console.log(ArrayBuffer.isView(u8), ArrayBuffer.isView(buf), buf.slice(0, 2).byteLength);
            """
        )
        self.assertEqual(
            out.strip().splitlines(),
            ["12345678", "0,13,255", "3,5", "true false 2"],
        )

    def test_sharedarraybuffer_dataview_atomics_and_intl(self) -> None:
        out = self._run_js(
            """
            const sab = new SharedArrayBuffer(16);
            const i32 = new Int32Array(sab);
            i32[0] = 10;
            console.log(Atomics.add(i32, 0, 5), i32[0]);
            console.log(Atomics.compareExchange(i32, 0, 15, 21), i32[0]);
            console.log(Atomics.load(i32, 0), Atomics.isLockFree(4));

            const dv = new DataView(sab);
            dv.setInt16(4, 0x1234, true);
            dv.setFloat64(8, 12.5, true);
            console.log(dv.getInt16(4, true), dv.getFloat64(8, true));
            console.log(ArrayBuffer.isView(dv), typeof SharedArrayBuffer);

            const usd = new Intl.NumberFormat("en-US", {
                style: "currency",
                currency: "USD",
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            });
            const collator = new Intl.Collator("en-US");
            const dtf = new Intl.DateTimeFormat("en-US", {
                year: "numeric", month: "2-digit", day: "2-digit",
                hour: "2-digit", minute: "2-digit", second: "2-digit"
            });
            console.log(usd.format(1234.5));
            console.log(collator.compare("b", "a"));
            console.log(dtf.format(new Date("2020-01-02T03:04:05Z")));
            """
        )
        self.assertEqual(
            out.strip().splitlines(),
            [
                "10 15",
                "15 21",
                "21 true",
                "4660 12.5",
                "true function",
                "$1,234.50",
                "1",
                "2020/01/02 03:04:05",
            ],
        )

    @unittest.skipUnless(NODE_BIN is not None, "Node.js not installed")
    def test_differential_node_new_features(self) -> None:
        js = """
        const buf = new ArrayBuffer(4);
        const u8 = new Uint8Array(buf);
        u8.set([10, 20, 30, 40]);
        const sub = u8.subarray(1, 3);
        sub[0] = 99;
        const fn = new Function("x", "y", "return x + y;");
        console.log(u8.join(","), fn(10, 20), eval("2 + 3 * 4"));
        """
        py_out = self._run_js(js, source_type="script")
        node_proc = subprocess.run([NODE_BIN, "-e", js], capture_output=True, text=True, check=True)
        self.assertEqual(py_out.strip(), node_proc.stdout.strip())


if __name__ == "__main__":
    unittest.main()
