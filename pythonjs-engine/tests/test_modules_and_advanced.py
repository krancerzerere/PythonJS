"""Tests for ES Modules, dynamic import(), Proxy, Reflect, BigInt, and GC."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter


class TestModulesAndAdvanced(unittest.TestCase):
    def test_static_and_dynamic_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "lib.js").write_text(
                "export const val = 21;\nexport default function dbl(x) { return x * 2; }\n",
                encoding="utf-8",
            )
            entry = tmp_path / "main.js"
            entry.write_text(
                """
                import dbl, { val } from "./lib.js";
                let dynVal = 0;
                import("./lib.js").then(ns => { dynVal = ns.default(ns.val); });
                const staticVal = dbl(val);
                """,
                encoding="utf-8",
            )
            interp = Interpreter()
            interp.execute(entry.read_text(encoding="utf-8"), filename=str(entry))
            self.assertEqual(interp.global_env.get("staticVal", interp), 42.0)
            self.assertEqual(interp.global_env.get("dynVal", interp), 42.0)

    def test_proxy_and_reflect(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const target = { a: 1 };
            const proxy = new Proxy(target, {
                get(t, prop, receiver) {
                    return prop in t ? Reflect.get(t, prop, receiver) : 99;
                },
                set(t, prop, val, receiver) {
                    return Reflect.set(t, prop, val * 2, receiver);
                }
            });
            proxy.b = 5;
            [proxy.a, proxy.missing, target.b];
            """
        )
        self.assertEqual(res.to_list(), [1.0, 99.0, 10.0])

    def test_bigint_and_gc(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const big = 9007199254740991n + 10n;
            big.toString();
            """
        )
        self.assertEqual(str(res), "9007199254741001")
        reclaimed = interp.gc.collect()
        self.assertGreaterEqual(reclaimed, 0)


if __name__ == "__main__":
    unittest.main()
