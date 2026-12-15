"""Tests for functions, closures, default/rest params, destructuring, and `this`."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter


class TestFunctionsAndClosures(unittest.TestCase):
    def test_closures_and_recursion(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            function fact(n) {
                return n <= 1 ? 1 : n * fact(n - 1);
            }
            function makeAdder(x) {
                return y => x + y;
            }
            const add5 = makeAdder(5);
            [fact(5), add5(10)];
            """
        )
        self.assertEqual(res.to_list(), [120.0, 15.0])

    def test_default_rest_and_destructuring_params(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            function fn({ a, b = 10 }, [x, ...rest], ...extra) {
                return a + b + x + rest.length + extra.length;
            }
            fn({ a: 1 }, [2, 3, 4], 5, 6);
            """
        )
        self.assertEqual(res, 17.0)

    def test_this_binding_call_apply_bind_and_arrow(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const obj = {
                x: 42,
                getX() { return this.x; },
                getArrow() { return () => this.x; }
            };
            const unbound = obj.getX;
            const bound = unbound.bind({ x: 99 });
            const arrow = obj.getArrow();
            [obj.getX(), unbound.call({ x: 7 }), unbound.apply({ x: 8 }, []), bound(), arrow()];
            """
        )
        self.assertEqual(res.to_list(), [42.0, 7.0, 8.0, 99.0, 42.0])


if __name__ == "__main__":
    unittest.main()
