"""Tests for the pythonjs CLI commands (run, check, repl, version)."""

import subprocess
import sys
import unittest
from pathlib import Path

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
