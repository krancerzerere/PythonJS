"""Tests for JavaScript dynamic typing, coercion, equality, and special values."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter
from pythonjs.runtime.values import NULL, UNDEFINED


class TestTypesAndCoercion(unittest.TestCase):
    def test_typeof_semantics(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            [
                typeof undefined,
                typeof null,
                typeof true,
                typeof 42,
                typeof NaN,
                typeof "hi",
                typeof 10n,
                typeof Symbol("s"),
                typeof {},
                typeof [],
                typeof (() => {}),
                typeof undeclaredVar
            ]
            """
        )
        self.assertEqual(
            res.to_list(),
            [
                "undefined",
                "object",
                "boolean",
                "number",
                "number",
                "string",
                "bigint",
                "symbol",
                "object",
                "object",
                "function",
                "undefined",
            ],
        )

    def test_truthy_falsy_and_equality(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            [
                Boolean(0), Boolean(""), Boolean(null), Boolean(undefined), Boolean(NaN),
                Boolean([]), Boolean({}), Boolean("0"), Boolean(new Boolean(false)),
                null == undefined, null === undefined,
                "5" == 5, "5" === 5,
                true == 1, false == 0,
                NaN === NaN, Object.is(NaN, NaN), Object.is(+0, -0)
            ]
            """
        )
        self.assertEqual(
            res.to_list(),
            [
                False, False, False, False, False,
                True, True, True, True,
                True, False,
                True, False,
                True, True,
                False, True, False,
            ],
        )

    def test_coercion_operators_and_infinity(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            [
                "5" + 2,
                "5" - 2,
                "5" * "2",
                1 / 0,
                -1 / 0,
                0 / 0,
                null ?? "fallback",
                0 ?? "fallback",
                0 || "fallback"
            ]
            """
        )
        vals = res.to_list()
        self.assertEqual(vals[0], "52")
        self.assertEqual(vals[1], 3.0)
        self.assertEqual(vals[2], 10.0)
        self.assertEqual(vals[3], float("inf"))
        self.assertEqual(vals[4], float("-inf"))
        self.assertTrue(math.isnan(vals[5]))
        self.assertEqual(vals[6], "fallback")
        self.assertEqual(vals[7], 0.0)
        self.assertEqual(vals[8], "fallback")


if __name__ == "__main__":
    unittest.main()
