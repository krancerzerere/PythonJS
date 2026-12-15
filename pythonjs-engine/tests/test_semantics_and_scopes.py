"""Tests for semantic analysis, hoisting, TDZ, and lexical scopes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.analyzer import SemanticError
from pythonjs.runtime import Interpreter
from pythonjs.runtime.errors import JSErrorException


class TestSemanticsAndScopes(unittest.TestCase):
    def test_const_requires_initializer(self) -> None:
        interp = Interpreter()
        with self.assertRaises(SemanticError):
            interp.check("const x;")

    def test_duplicate_let_raises(self) -> None:
        interp = Interpreter()
        with self.assertRaises(SemanticError):
            interp.check("let x = 1; let x = 2;")

    def test_return_outside_function_raises(self) -> None:
        interp = Interpreter()
        with self.assertRaises(SemanticError):
            interp.check("return 1;")

    def test_var_hoisting_and_function_hoisting(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const beforeVar = x;
            var x = 10;
            const fnRes = add(2, 3);
            function add(a, b) { return a + b; }
            [beforeVar === undefined, x, fnRes];
            """
        )
        self.assertEqual(res.to_list(), [True, 10.0, 5.0])

    def test_tdz_reference_error(self) -> None:
        interp = Interpreter()
        with self.assertRaises(JSErrorException) as ctx:
            interp.execute("const y = x + 1; let x = 5;")
        self.assertEqual(ctx.exception.js_value.get("name"), "ReferenceError")

    def test_const_reassignment_type_error(self) -> None:
        interp = Interpreter()
        with self.assertRaises(JSErrorException) as ctx:
            interp.execute("const a = 1; a = 2;")
        self.assertEqual(ctx.exception.js_value.get("name"), "TypeError")

    def test_for_let_closure_capture(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const fns = [];
            for (let i = 0; i < 3; i++) {
                fns.push(() => i);
            }
            fns.map(f => f());
            """
        )
        self.assertEqual(res.to_list(), [0.0, 1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
