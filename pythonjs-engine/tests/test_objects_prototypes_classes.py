"""Tests for objects, property descriptors, prototypes, and classes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter


class TestObjectsPrototypesClasses(unittest.TestCase):
    def test_prototype_chain_and_descriptors(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const base = { greet() { return "hi"; } };
            const child = Object.create(base);
            Object.defineProperty(child, "secret", { value: 123, writable: false, enumerable: false });
            child.secret = 999; // ignored in sloppy mode
            [child.greet(), child.secret, Object.keys(child).length, child.hasOwnProperty("greet")];
            """
        )
        self.assertEqual(res.to_list(), ["hi", 123.0, 0.0, False])

    def test_class_inheritance_super_getters_static(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            class Shape {
                constructor(color) { this.color = color; }
                describe() { return `Shape(${this.color})`; }
                static kind() { return "2D"; }
            }
            class Rect extends Shape {
                constructor(color, w, h) {
                    super(color);
                    this.w = w;
                    this.h = h;
                }
                get area() { return this.w * this.h; }
                describe() { return `${super.describe()} ${this.area}`; }
            }
            const r = new Rect("blue", 3, 4);
            [r.describe(), r instanceof Rect, r instanceof Shape, Rect.kind()];
            """
        )
        self.assertEqual(res.to_list(), ["Shape(blue) 12", True, True, "2D"])


if __name__ == "__main__":
    unittest.main()
