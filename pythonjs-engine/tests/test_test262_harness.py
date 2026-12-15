"""Test262-compatible test harness and curated conformance suite for PythonJS 0.4.0.

Parses standard Test262 YAML frontmatter (`/*--- ... ---*/`), provides Test262
`assert` helpers (`sameValue`, `notSameValue`, `throws`, `$DONE`), and records
individual test outcomes as PASS, FAIL, or UNSUPPORTED (never counting
unsupported/skipped tests as passing).
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pythonjs.analyzer import SemanticError
from pythonjs.lexer import LexerError
from pythonjs.parser import ParseError
from pythonjs.runtime.errors import JSErrorException
from pythonjs.runtime.interpreter import Interpreter

TEST262_PRELUDE = """
function Test262Error(message) {
    this.name = "Test262Error";
    this.message = message || "";
}
Test262Error.prototype = Object.create(Error.prototype);
Test262Error.prototype.constructor = Test262Error;

const assert = {
    sameValue(actual, expected, message) {
        if (!Object.is(actual, expected)) {
            throw new Test262Error((message ? message + ": " : "") + "Expected SameValue(" + String(actual) + ", " + String(expected) + ")");
        }
    },
    notSameValue(actual, unexpected, message) {
        if (Object.is(actual, unexpected)) {
            throw new Test262Error((message ? message + ": " : "") + "Expected not SameValue(" + String(actual) + ", " + String(unexpected) + ")");
        }
    },
    throws(expectedErrorCtor, fn, message) {
        let threw = false;
        let err = null;
        try {
            fn();
        } catch (e) {
            threw = true;
            err = e;
        }
        if (!threw) {
            throw new Test262Error((message ? message + ": " : "") + "Expected function to throw");
        }
        if (expectedErrorCtor && !(err instanceof expectedErrorCtor)) {
            throw new Test262Error((message ? message + ": " : "") + "Expected " + expectedErrorCtor.name + ", got " + (err && err.name));
        }
    }
};
"""


@dataclass
class Test262Meta:
    description: str
    flags: List[str]
    features: List[str]
    negative_phase: Optional[str] = None
    negative_type: Optional[str] = None


def parse_frontmatter(source: str) -> Test262Meta:
    m = re.search(r"/\*---\s*(.*?)\s*---\*/", source, flags=re.DOTALL)
    if not m:
        return Test262Meta(description="", flags=[], features=[])
    raw = m.group(1)
    desc_m = re.search(r"description:\s*(.+)", raw)
    flags_m = re.search(r"flags:\s*\[([^\]]*)\]", raw)
    feat_m = re.search(r"features:\s*\[([^\]]*)\]", raw)
    neg_phase_m = re.search(r"phase:\s*(\w+)", raw)
    neg_type_m = re.search(r"type:\s*(\w+)", raw)
    flags = [f.strip() for f in flags_m.group(1).split(",") if f.strip()] if flags_m else []
    features = [f.strip() for f in feat_m.group(1).split(",") if f.strip()] if feat_m else []
    return Test262Meta(
        description=desc_m.group(1).strip() if desc_m else "",
        flags=flags,
        features=features,
        negative_phase=neg_phase_m.group(1).strip() if neg_phase_m else None,
        negative_type=neg_type_m.group(1).strip() if neg_type_m else None,
    )


UNSUPPORTED_FEATURES = set()


def run_test262_case(source: str) -> str:
    """Returns 'PASS', 'UNSUPPORTED', or raises AssertionError on FAIL."""
    meta = parse_frontmatter(source)
    if any(f in UNSUPPORTED_FEATURES for f in meta.features):
        return "UNSUPPORTED"

    is_async = "async" in meta.flags
    source_type = "module" if "module" in meta.flags else ("script" if "noStrict" in meta.flags else "module")
    async_prelude = ""
    if is_async:
        async_prelude = """
let __doneCalled = false;
let __doneErr = null;
function $DONE(err) {
    __doneCalled = true;
    __doneErr = err || null;
}
"""
    full_src = TEST262_PRELUDE + async_prelude + "\n" + source

    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            interp = Interpreter()
            interp.execute(full_src, source_type=source_type)
            if is_async:
                interp.execute(
                    "if (!__doneCalled) throw new Test262Error('$DONE was not called');\n"
                    "if (__doneErr) throw __doneErr;\n",
                    env=interp.global_env,
                    source_type=source_type,
                )
    except (LexerError, ParseError, SemanticError) as exc:
        if meta.negative_phase in ("parse", "early"):
            if meta.negative_type is None or meta.negative_type in str(exc) or meta.negative_type == "SyntaxError":
                return "PASS"
        raise AssertionError(f"Unexpected {type(exc).__name__}: {exc}") from exc
    except JSErrorException as exc:
        if meta.negative_phase == "runtime":
            err_name = exc.js_value.get("name", None) if hasattr(exc.js_value, "get") else str(exc.js_value)
            if meta.negative_type is None or err_name == meta.negative_type:
                return "PASS"
        raise AssertionError(f"Unexpected JS runtime error: {exc}") from exc

    if meta.negative_phase is not None:
        raise AssertionError(f"Expected {meta.negative_phase} {meta.negative_type}, but succeeded")
    return "PASS"


CURATED_TEST262_CASES: Dict[str, str] = {
    "language/types/samevalue_zero_and_nan": """
    /*---
    description: Object.is distinguishes -0/+0 and treats NaN as equal to NaN
    ---*/
    assert.sameValue(Object.is(NaN, NaN), true);
    assert.sameValue(Object.is(+0, -0), false);
    assert.sameValue(+0 === -0, true);
    assert.notSameValue(1 / -0, 1 / +0);
    """,
    "language/expressions/coercion_to_primitive": """
    /*---
    description: Symbol.toPrimitive controls hint-based primitive coercion
    ---*/
    const o = {
        [Symbol.toPrimitive](hint) {
            if (hint === "number") return 7;
            if (hint === "string") return "str";
            return 10;
        }
    };
    assert.sameValue(Number(o), 7);
    assert.sameValue(String(o), "str");
    assert.sameValue(o + 5, 15);
    """,
    "language/statements/for_let_per_iteration_binding": """
    /*---
    description: Per-iteration lexical bindings in for(let) loops
    ---*/
    const fns = [];
    for (let i = 0; i < 4; i++) {
        fns.push(() => i);
    }
    assert.sameValue(fns.map(f => f()).join(","), "0,1,2,3");
    """,
    "language/expressions/class_private_brand_check": """
    /*---
    description: Private field brand check with 'in' and TypeError on unbranded objects
    ---*/
    class Box {
        #v = 123;
        static isBox(x) { return #v in x; }
        getV() { return this.#v; }
    }
    const b = new Box();
    assert.sameValue(Box.isBox(b), true);
    assert.sameValue(Box.isBox({}), false);
    assert.sameValue(b.getV(), 123);
    assert.throws(TypeError, () => b.#v);
    """,
    "language/statements/try_finally_abrupt_override": """
    /*---
    description: Abrupt completion in finally overrides try return/throw
    ---*/
    function retOverride() {
        try { return 1; } finally { return 2; }
    }
    function throwOverride() {
        try { throw new Error("try"); } finally { return 3; }
    }
    assert.sameValue(retOverride(), 2);
    assert.sameValue(throwOverride(), 3);
    """,
    "language/expressions/async_top_level_await_and_async_iter": """
    /*---
    description: Async generator and for-await-of with $DONE
    flags: [async]
    ---*/
    async function* seq() {
        yield await Promise.resolve(10);
        yield 20;
    }
    (async () => {
        let sum = 0;
        for await (const x of seq()) sum += x;
        assert.sameValue(sum, 30);
    })().then(() => $DONE(), (e) => $DONE(e));
    """,
    "built-ins/Object/define_properties_and_freeze": """
    /*---
    description: Object.defineProperties, freeze, and strict non-configurable delete
    ---*/
    const obj = {};
    Object.defineProperties(obj, {
        a: { value: 1, writable: true, configurable: false, enumerable: true },
        b: { get() { return this.a + 1; }, enumerable: true, configurable: true },
    });
    assert.sameValue(obj.b, 2);
    assert.throws(TypeError, () => { delete obj.a; });
    Object.freeze(obj);
    assert.sameValue(Object.isFrozen(obj), true);
    """,
    "built-ins/Array/isArray_proxy_and_sort": """
    /*---
    description: Array.isArray unwraps Proxy and Array.prototype.sort defaults to UTF-16 code unit order
    ---*/
    assert.sameValue(Array.isArray(new Proxy([], {})), true);
    assert.sameValue([10, 2, 1].sort().join(","), "1,10,2");
    """,
    "built-ins/String/utf16_surrogate_semantics": """
    /*---
    description: String length and indexing operate on UTF-16 code units
    ---*/
    const s = "😀x";
    assert.sameValue(s.length, 3);
    assert.sameValue(s.charCodeAt(0), 0xD83D);
    assert.sameValue(s.charCodeAt(1), 0xDE00);
    assert.sameValue(s.codePointAt(0), 0x1F600);
    assert.sameValue(s[2], "x");
    """,
    "language/negative/const_reassign_type_error": """
    /*---
    description: Reassigning a const binding throws TypeError at runtime
    negative:
      phase: runtime
      type: TypeError
    ---*/
    const c = 1;
    c = 2;
    """,
    "language/negative/escaped_keyword_syntax_error": """
    /*---
    description: Escaped reserved keyword raises parse/early error
    negative:
      phase: parse
      type: SyntaxError
    ---*/
    const \\u0069f = 1;
    """,
    "language/statements/with_sloppy_lookup_and_unscopables": """
    /*---
    description: with statement resolves object properties and respects Symbol.unscopables
    flags: [noStrict]
    features: [with-statement]
    ---*/
    const obj = { a: 10, b: 20, [Symbol.unscopables]: { b: true } };
    let b = 99;
    with (obj) {
        assert.sameValue(a, 10);
        assert.sameValue(b, 99);
        a = 15;
    }
    assert.sameValue(obj.a, 15);
    """,
    "built-ins/TypedArray/uint8_and_buffer_view": """
    /*---
    description: ArrayBuffer and TypedArray view semantics
    features: [TypedArray]
    ---*/
    const buf = new ArrayBuffer(4);
    const u8 = new Uint8Array(buf);
    u8[0] = 257;
    u8[1] = 2;
    assert.sameValue(u8[0], 1);
    assert.sameValue(ArrayBuffer.isView(u8), true);
    assert.sameValue(u8.reduce((a, b) => a + b, 0), 3);
    """,
    "language/eval/direct_eval_and_function_ctor": """
    /*---
    description: Direct eval and new Function() execution
    features: [eval]
    ---*/
    let x = 5;
    assert.sameValue(eval("x + 7"), 12);
    const add = new Function("a", "b", "return a + b;");
    assert.sameValue(add(3, 4), 7);
    """,
    "intl/numberformat_supported": """
    /*---
    description: Intl.NumberFormat basic support
    features: [Intl]
    ---*/
    assert.sameValue(new Intl.NumberFormat("en-US").format(1234.5), "1,234.5");
    """,
}


class TestTest262ConformanceSuite(unittest.TestCase):
    def test_curated_test262_cases(self) -> None:
        results: Dict[str, str] = {}
        for name, src in CURATED_TEST262_CASES.items():
            results[name] = run_test262_case(src)

        passed = [k for k, v in results.items() if v == "PASS"]
        unsupported = [k for k, v in results.items() if v == "UNSUPPORTED"]
        # Ensure unsupported cases are explicitly tracked and never counted as PASS
        self.assertEqual(len(passed), 15)
        self.assertEqual(unsupported, [])


if __name__ == "__main__":
    unittest.main()
