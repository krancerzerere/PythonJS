// PythonJS Conformance & Integration Test Program
function assert(cond, msg) {
    if (!cond) throw new Error("Assertion failed: " + msg);
}

// 1. Scopes, Hoisting & Closures
assert(hoistedVar === undefined, "var should hoist as undefined");
var hoistedVar = 123;
assert(hoistedFn(4) === 16, "function declaration should hoist");
function hoistedFn(n) { return n * n; }

// 2. Destructuring & Spread
const [head, , third, ...rest] = [10, 20, 30, 40, 50];
assert(head === 10 && third === 30 && rest.length === 2, "array destructuring");
const { a, b: renamed = 99 } = { a: 1 };
assert(a === 1 && renamed === 99, "object destructuring with default");

// 3. Classes, Prototypes, Getters/Setters, super
class Base {
    constructor(v) { this._v = v; }
    get val() { return this._v; }
    compute() { return this._v * 2; }
}
class Derived extends Base {
    compute() { return super.compute() + 1; }
}
const d = new Derived(10);
assert(d.val === 10 && d.compute() === 21, "class inheritance and super");

// 4. Exceptions & finally
let finallyRan = false;
try {
    throw new TypeError("bad type");
} catch (err) {
    assert(err instanceof TypeError && err.message === "bad type", "catch TypeError");
} finally {
    finallyRan = true;
}
assert(finallyRan === true, "finally block ran");

// 5. Standard Library: Map, Set, JSON, RegExp, Math
const map = new Map([["k1", 100]]);
map.set("k2", 200);
assert(map.size === 2 && map.get("k2") === 200, "Map API");
assert(JSON.parse(JSON.stringify({ ok: true, arr: [1, 2] })).arr[1] === 2, "JSON roundtrip");
assert(/hello\s+world/i.test("HELLO   world"), "RegExp test");
assert(Math.trunc(-3.9) === -3 && Math.sign(-42) === -1, "Math trunc/sign");

console.log("ALL_CONFORMANCE_TESTS_PASSED");
