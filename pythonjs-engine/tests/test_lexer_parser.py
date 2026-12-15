"""Tests for the PythonJS Lexer and Parser."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.lexer import Lexer, LexerError, TokenType
from pythonjs.parser import ParseError, Parser
from pythonjs.parser import ast_nodes as ast


class TestLexerAndParser(unittest.TestCase):
    def test_tokens_numbers_strings_bigint_regex(self) -> None:
        src = "const a = 1_000; const b = 0xff; const c = 42n; const re = /abc/gi; const s = 'hi\\n';"
        tokens = Lexer(src).tokenize()
        types = [t.type for t in tokens]
        self.assertIn(TokenType.NUMBER, types)
        self.assertIn(TokenType.BIGINT, types)
        self.assertIn(TokenType.REGEX, types)
        self.assertIn(TokenType.STRING, types)
        nums = [t.value for t in tokens if t.type == TokenType.NUMBER]
        self.assertEqual(nums, [1000.0, 255.0])
        bigs = [t.value for t in tokens if t.type == TokenType.BIGINT]
        self.assertEqual(bigs, [42])

    def test_template_literal_nested_braces(self) -> None:
        src = "const x = `a ${ { k: 1 }.k + `b ${2}` } c`;"
        tokens = Lexer(src).tokenize()
        prog = Parser(tokens).parse()
        self.assertEqual(len(prog.body), 1)
        stmt = prog.body[0]
        self.assertIsInstance(stmt, ast.VariableDeclaration)

    def test_unterminated_string_raises(self) -> None:
        with self.assertRaises(LexerError):
            Lexer('const s = "unterminated').tokenize()

    def test_arrow_vs_parenthesized_expr(self) -> None:
        prog = Parser(Lexer("const f = (a, b = 1) => a + b; const g = (1 + 2);").tokenize()).parse()
        decl1 = prog.body[0]
        decl2 = prog.body[1]
        assert isinstance(decl1, ast.VariableDeclaration)
        assert isinstance(decl2, ast.VariableDeclaration)
        self.assertIsInstance(decl1.declarations[0].init, ast.ArrowFunctionExpression)
        self.assertIsInstance(decl2.declarations[0].init, ast.BinaryExpression)

    def test_asi_and_parse_error_location(self) -> None:
        prog = Parser(Lexer("let a = 1\nlet b = 2\n").tokenize()).parse()
        self.assertEqual(len(prog.body), 2)
        with self.assertRaises(ParseError) as ctx:
            Parser(Lexer("const = 5;", filename="bad.js").tokenize()).parse()
        self.assertEqual(ctx.exception.location.file, "bad.js")
        self.assertEqual(ctx.exception.location.line, 1)


if __name__ == "__main__":
    unittest.main()
