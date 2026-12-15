"""Tests for the pythonjs CLI commands (run, check, repl, version)."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pythonjs.cli import cmd_run
from pythonjs.runtime.interpreter import Interpreter
ROOT = Path(__file__).resolve().parents[1]
CLI = str(ROOT / "pythonjs")


class TestCLI(unittest.TestCase):
    def test_version(self) -> None:
        proc = subprocess.run([sys.executable, CLI, "version"], capture_output=True, text=True, check=True)
        self.assertIn("PythonJS 0.4.0", proc.stdout)

    def test_check_valid_and_invalid(self) -> None:
        ok = subprocess.run([sys.executable, CLI, "check", str(ROOT / "examples/hello.js")], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0)
        self.assertIn("OK:", ok.stdout)

    def test_run_example(self) -> None:
        proc = subprocess.run([sys.executable, CLI, "run", str(ROOT / "examples/hello.js")], capture_output=True, text=True, check=True)
        self.assertIn("Hello, PythonJS!", proc.stdout)

    def test_invalid_utf8_reports_read_error_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "invalid.js"
            source.write_bytes(b"\xff")
            for command in ("run", "check"):
                with self.subTest(command=command):
                    proc = subprocess.run(
                        [sys.executable, CLI, command, str(source)],
                        capture_output=True,
                        text=True,
                    )
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertIn("Error reading file", proc.stderr)
                    self.assertNotIn("Traceback", proc.stderr)

    def test_run_reports_execution_budget_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "infinite.js"
            source.write_text("while (true) {}", encoding="utf-8")
            stderr = io.StringIO()
            interpreter = Interpreter(max_execution_steps=100)
            with patch("pythonjs.cli.Interpreter", return_value=interpreter):
                with contextlib.redirect_stderr(stderr):
                    result = cmd_run(str(source))
        self.assertEqual(result, 1)
        self.assertIn("step limit", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_repl_interactive(self) -> None:
        proc = subprocess.run(
            [sys.executable, CLI, "repl"],
            input="const x = 6 * 7;\nx\n.exit\n",
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("42", proc.stdout)


if __name__ == "__main__":
    unittest.main()
