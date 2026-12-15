"""Tests for Promises, async/await, event loop microtasks, and Generators."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.runtime import Interpreter


class TestAsyncPromisesGenerators(unittest.TestCase):
    def test_promise_microtask_ordering_vs_settimeout(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            const log = [];
            setTimeout(() => log.push("timeout"), 0);
            Promise.resolve().then(() => log.push("micro1")).then(() => log.push("micro2"));
            log.push("sync");
            log;
            """
        )
        self.assertEqual(res.to_list(), ["sync", "micro1", "micro2", "timeout"])

    def test_async_await_try_catch_and_promise_all(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            let output = null;
            async function failFast() {
                throw new Error("boom");
            }
            async function run() {
                let caught = "";
                try {
                    await failFast();
                } catch (e) {
                    caught = e.message;
                }
                const vals = await Promise.all([Promise.resolve(10), 20, Promise.resolve(30)]);
                output = caught + ":" + vals.reduce((a, b) => a + b, 0);
            }
            run();
            """
        )
        self.assertEqual(interp.global_env.get("output", interp), "boom:60")

    def test_generators_yield_and_send(self) -> None:
        interp = Interpreter()
        res = interp.execute(
            """
            function* accum() {
                let total = 0;
                while (true) {
                    const inc = yield total;
                    if (inc === null) break;
                    total += inc || 0;
                }
                return total;
            }
            const g = accum();
            const r1 = g.next().value;
            const r2 = g.next(5).value;
            const r3 = g.next(10).value;
            const r4 = g.next(null);
            [r1, r2, r3, r4.value, r4.done];
            """
        )
        self.assertEqual(res.to_list(), [0.0, 5.0, 15.0, 15.0, True])


if __name__ == "__main__":
    unittest.main()
