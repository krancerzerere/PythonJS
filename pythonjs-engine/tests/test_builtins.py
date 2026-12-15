"""Tests for JavaScript Standard Library built-ins."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter


class TestBuiltins(unittest.TestCase):
    def test_array_and_string_methods(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const arr = [10, 2, 30, 4];
            arr.sort((a, b) => a - b);
            const sum = arr.reduce((acc, x) => acc + x, 0);
            const s = "  hello, world!  ".trim().toUpperCase().replace("WORLD", "JS");
            [arr.join("-"), sum, s, [1, [2, [3]]].flat(2).length];
            """
        )
        self.assertEqual(res.to_list(), ["2-4-10-30", 46.0, "HELLO, JS!", 3.0])

    def test_math_and_number(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            [
                Math.floor(4.9),
                Math.ceil(4.1),
                Math.round(4.5),
                Math.round(-0.5) === 0,
                Math.max(1, 5, 3),
                Number.isInteger(5.0),
                Number.isNaN("NaN"),
                isNaN("NaN"),
                (3.14159).toFixed(2)
            ]
            """
        )
        self.assertEqual(res.to_list(), [4.0, 5.0, 5.0, True, 5.0, True, False, True, "3.14"])

    def test_json_date_and_regexp(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const obj = JSON.parse('{"a":1,"b":[2,3]}');
            const str = JSON.stringify({ x: 1, y: undefined, z: "ok" });
            const d = new Date("2026-01-15T12:00:00.000Z");
            const re = /([a-z]+)(\\d+)/gi;
            const m = re.exec("abc123");
            [obj.b[1], str, d.getUTCFullYear(), m[1], m[2], /test/i.test("TEST")];
            """
        )
        self.assertEqual(res.to_list(), [3.0, '{"x":1,"z":"ok"}', 2026.0, "abc", "123", True])

    def test_map_set_weakmap_weakset(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const m = new Map();
            m.set("a", 1);
            m.set(NaN, 2);
            const s = new Set([1, 2, 2, 3, NaN, NaN]);
            const key = {};
            const wm = new WeakMap();
            wm.set(key, "secret");
            const ws = new WeakSet([key]);
            [m.get("a"), m.get(NaN), m.size, s.size, wm.get(key), ws.has(key)];
            """
        )
        self.assertEqual(res.to_list(), [1.0, 2.0, 2.0, 4.0, "secret", True])


if __name__ == "__main__":
    unittest.main()
