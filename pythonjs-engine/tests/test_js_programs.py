"""Runs standalone .js test programs and examples via PythonJS."""

import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pythonjs.runtime import Interpreter


class TestJSPrograms(unittest.TestCase):
    def test_conformance_suite_js(self) -> None:
        buf = io.StringIO()
        interp = Interpreter(stdout=buf)
        js_path = ROOT / "tests/js/conformance_suite.js"
        interp.execute(js_path.read_text(encoding="utf-8"), filename=str(js_path))
        self.assertIn("ALL_CONFORMANCE_TESTS_PASSED", buf.getvalue())

    def test_all_examples_run_cleanly(self) -> None:
        for js_file in [
            ROOT / "examples/hello.js",
            ROOT / "examples/closures_and_classes.js",
            ROOT / "examples/async_promises.js",
            ROOT / "examples/generators_iterators.js",
            ROOT / "examples/last_light.js",
            ROOT / "examples/modules/main.js",
        ]:
            buf = io.StringIO()
            interp = Interpreter(stdout=buf)
            interp.execute(js_file.read_text(encoding="utf-8"), filename=str(js_file))
            self.assertTrue(len(buf.getvalue().strip()) > 0, f"Empty output for {js_file}")

    def test_last_light_game_reaches_rescue_ending(self) -> None:
        buf = io.StringIO()
        interp = Interpreter(stdout=buf)
        js_path = ROOT / "examples/last_light.js"
        interp.execute(js_path.read_text(encoding="utf-8"), filename=str(js_path))
        output = buf.getvalue()
        self.assertIn("LAST LIGHT: SHACKLETON", output)
        self.assertIn("Dust front:", output)
        self.assertIn("RESCUE CONFIRMED", output)
        self.assertIn("Days survived: 12/12", output)
        self.assertIn("Mara — engineer, health 100", output)
        self.assertIn("Final orders executed: 24", output)


if __name__ == "__main__":
    unittest.main()
